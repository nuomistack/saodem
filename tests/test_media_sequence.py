"""Application media selection and native intro-to-loop playback."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from saodem import apps, intro, media_splash

ROOT = Path(__file__).resolve().parents[1]


class MediaSequenceTest(unittest.TestCase):
    def test_each_application_launches_its_own_intro_and_loop(self):
        for name in ('claude', 'codex'):
            with self.subTest(app=name), patch.object(media_splash, 'play_overlay', return_value=True) as play:
                with patch.object(media_splash.sys, 'stdout', SimpleNamespace(isatty=lambda: True, buffer=io.BytesIO())):
                    with patch.dict(os.environ, {'TERM': 'xterm-256color', 'SAODEM_INLINE': 'on', 'TERM_PROGRAM': 'apple_terminal'}):
                        self.assertTrue(intro.play_on_terminal(apps.get(name)))
                movie, duration, loop = play.call_args.args
                self.assertEqual(movie.parent.parent.name, name)
                self.assertEqual(loop.parent.parent.name, name)
                self.assertEqual((movie.name, loop.name), ('intro.mp4', 'loop.mp4'))
                self.assertGreater(duration, 10)

    def test_embedded_terminal_without_host_override_skips_window_overlay(self):
        with patch.object(media_splash, 'play_overlay') as play:
            with patch.object(media_splash.sys, 'stdout', SimpleNamespace(buffer=io.BytesIO(), isatty=lambda: True)):
                with patch.dict(os.environ, {'TERM': 'xterm-256color', 'TERM_PROGRAM': 'vscode', 'SAODEM_OVERLAY_HOST': '', 'SAODEM_INLINE': 'on'}):
                    self.assertFalse(media_splash.play_intro('claude'))
                    play.assert_not_called()

    def test_native_sequence_has_no_playback_timeout(self):
        with patch.object(media_splash, 'DARWIN', True), patch.object(media_splash, '_compiled_overlay_bin', return_value=Path('/player')):
            with patch.object(media_splash, '_run_interruptible', return_value=True) as launch:
                media_splash.play_swift(Path('/intro.mp4'), None, 10.04, Path('/loop.mp4'))
                self.assertIsNone(launch.call_args.args[1])
                self.assertEqual(Path(launch.call_args.kwargs['env']['SAODEM_OVERLAY_LOOP']), Path('/loop.mp4'))


LOOP_HARNESS = r'''let nsapp = NSApplication.shared
nsapp.setActivationPolicy(.regular)
let previous = NSWorkspace.shared.frontmostApplication
nsapp.finishLaunching()
nsapp.activate(ignoringOtherApps: true)
func pump(_ seconds: TimeInterval) {
    let until = Date(timeIntervalSinceNow: seconds)
    while Date() < until {
        if let event = nsapp.nextEvent(matching: .any, until: until, inMode: .default, dequeue: true) {
            nsapp.sendEvent(event)
        }
    }
}
let host = NSWindow(contentRect: NSRect(x: 200, y: 200, width: 700, height: 450), styleMask: [.titled, .closable], backing: .buffered, defer: false)
host.makeKeyAndOrderFront(nil)
pump(0.2)
let delegate = App(path: CommandLine.arguments[1])
let window = KeyableWindow(contentRect: App.coverFrame(from: host.frame), styleMask: [.borderless], backing: .buffered, defer: false)
let sequence = App.blendedSequence(openingURL: URL(fileURLWithPath: CommandLine.arguments[1]),
                                   loopURL: URL(fileURLWithPath: CommandLine.arguments[2]))!
let first = sequence.opening
precondition(first.videoComposition == nil, "Opening still requires video composition")
precondition(abs(first.forwardPlaybackEndTime.seconds + sequence.transition.asset.duration.seconds - first.asset.tracks(withMediaType: .video).first!.timeRange.duration.seconds) < 0.001, "Opening frames were lost at transition")
precondition((sequence.transition.videoComposition!.instructions.last! as! AVVideoCompositionInstruction).layerInstructions.count == 2, "Transition has no crossfade")
precondition(abs(sequence.transition.videoComposition!.instructions.last!.timeRange.duration.seconds - 0.15) < 0.001, "Crossfade duration changed")
for item in [sequence.transition, sequence.loop] {
    let reader = try AVAssetReader(asset: item.asset)
    let output = AVAssetReaderVideoCompositionOutput(videoTracks: item.asset.tracks(withMediaType: .video),
                                                    videoSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
    output.videoComposition = item.videoComposition
    reader.timeRange = item.videoComposition!.instructions.last!.timeRange
    reader.add(output)
    precondition(reader.startReading(), "Crossfade decoder did not start")
    var frames = 0
    while let sample = output.copyNextSampleBuffer() {
        let buffer = CMSampleBufferGetImageBuffer(sample)!
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        let bytes = CVPixelBufferGetBaseAddress(buffer)!.assumingMemoryBound(to: UInt8.self)
        let row = CVPixelBufferGetBytesPerRow(buffer)
        let width = CVPixelBufferGetWidth(buffer)
        let height = CVPixelBufferGetHeight(buffer)
        var energy = 0
        for y in stride(from: height / 8, to: height, by: height / 4) {
            for x in stride(from: width / 8, to: width, by: width / 4) {
                let offset = y * row + x * 4
                energy += Int(bytes[offset]) + Int(bytes[offset + 1]) + Int(bytes[offset + 2])
            }
        }
        CVPixelBufferUnlockBaseAddress(buffer, .readOnly)
        precondition(energy > 200, "Crossfade rendered a black frame")
        frames += 1
    }
    precondition(reader.status == .completed && frames >= 3, "Crossfade frames did not decode")
}
let queue = AVQueuePlayer(items: [first])
delegate.player = queue
delegate.loopItem = sequence.loop
delegate.transitionItem = sequence.transition
delegate.window = window
delegate.lockedWindowID = CGWindowID(host.windowNumber)
delegate.videoView = App.makeVideoView(player: queue, frame: NSRect(origin: .zero, size: window.frame.size))
window.contentView = delegate.videoView
delegate.playbackMuted = true
delegate.playbackPrepared = false
delegate.enqueueLoop(after: first)
var transitions = 0
let transitionObserver = queue.observe(\.currentItem, options: [.new]) { queue, _ in
    if let item = queue.currentItem, item !== first {
        DispatchQueue.main.async { transitions += 1 }
    }
}
delegate.observePlayer()
delegate.syncToTerminal()
pump(9)
precondition(transitions == 0, "Opening video was truncated")
precondition(queue.items().count >= 3, "Loop was not queued during opening")
for _ in 0..<400 {
    pump(0.01)
    precondition(queue.rate > 0, "Opening-to-loop transition paused playback")
}
pump(10)
precondition(transitions > 0 && !delegate.finishing, "Opening did not switch to loop")
precondition(transitions >= 3, "Loop did not repeat")
precondition(queue.rate > 0 && queue.isMuted, "Loop stopped or ignored mute")
delegate.setPresented(false)
pump(0.2)
precondition(queue.rate == 0 && queue.isMuted, "Hidden loop kept playing")
delegate.syncToTerminal()
pump(0.3)
precondition(queue.rate > 0, "Restored loop did not resume")
queue.pause()
window.orderOut(nil)
host.orderOut(nil)
previous?.activate(options: [])
print("PASS: complete opening, repeated loop, mute and hide/restore")
'''


@unittest.skipUnless(sys.platform == 'darwin' and shutil.which('swiftc') and os.environ.get('SAODEM_GUI_TESTS') != 'off',
                     'Requires a macOS desktop and swiftc')
class NativeSequenceTest(unittest.TestCase):
    def test_both_actual_video_sequences(self):
        definitions = (ROOT / 'saodem/assets/PlayOverlay.swift').read_text().split('let args = CommandLine.arguments')[0]
        with tempfile.TemporaryDirectory() as folder:
            source, binary = Path(folder) / 'loop.swift', Path(folder) / 'loop'
            source.write_text(definitions + LOOP_HARNESS)
            compiled = subprocess.run(['swiftc', '-o', str(binary), str(source), '-framework', 'AppKit',
                                       '-framework', 'AVFoundation', '-framework', 'QuartzCore'], capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            for name in ('claude', 'codex'):
                with self.subTest(app=name):
                    movie, loop, _ = media_splash.media_paths(name)
                    checked = subprocess.run([str(binary), str(movie), str(loop)], capture_output=True, text=True, timeout=35)
                    self.assertEqual(checked.returncode, 0, checked.stderr)
                    self.assertIn('PASS:', checked.stdout)
