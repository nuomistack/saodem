"""Native macOS window tracking and splash interaction regression checks."""
import shutil
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESS = r"""extension VideoView {
    var videoBounds: NSRect { videoLayer.videoRect.offsetBy(dx: videoLayer.frame.minX, dy: videoLayer.frame.minY) }
}
let nsapp = NSApplication.shared
nsapp.setActivationPolicy(.regular)
let previousApp = NSWorkspace.shared.frontmostApplication
nsapp.finishLaunching()
nsapp.activate(ignoringOtherApps: true)
func pump(_ seconds: TimeInterval) {
    let deadline = Date(timeIntervalSinceNow: seconds)
    while Date() < deadline {
        if let event = nsapp.nextEvent(matching: .any, until: deadline, inMode: .default, dequeue: true) {
            nsapp.sendEvent(event)
        }
    }
}
precondition(App.trackingInterval(mousePressed: true, resizing: false, settling: false) == 1.0 / 240.0, "Title drag uses slow tracking")
precondition(App.trackingInterval(mousePressed: false, resizing: false, settling: false) == 1.0 / 60.0, "Idle tracking consumes excessive resources")
setenv("SAODEM_OVERLAY_HOST", "Terminal", 1)
unsetenv("SAODEM_VIDEO_FIT")
let defaultVideo = VideoView(frame: NSRect(x: 0, y: 0, width: 100, height: 100))
precondition(defaultVideo.videoLayer.videoGravity == .resizeAspectFill, "Default video does not fill the window")
setenv("SAODEM_VIDEO_FIT", "contain", 1)
setenv("SAODEM_OVERLAY_SCROLLBAR_WIDTH", "15", 1)
let host = NSWindow(contentRect: NSRect(x: 180, y: 180, width: 700, height: 450), styleMask: [.titled, .resizable, .closable, .miniaturizable], backing: .buffered, defer: false)
host.orderFrontRegardless()
pump(0.1)


let overlay = KeyableWindow(contentRect: App.coverFrame(from: host.frame), styleMask: [.borderless], backing: .buffered, defer: false)
overlay.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
overlay.level = .normal
overlay.orderFrontRegardless()
let delegate = App(path: "unused")
delegate.window = overlay
delegate.lockedWindowID = CGWindowID(host.windowNumber)
let nativeContent = host.convertToScreen(host.contentLayoutRect)
precondition(overlay.frame.maxY <= nativeContent.maxY + 1, "Overlay overlaps the native title bar")
precondition(overlay.frame.minX == host.frame.minX && overlay.frame.maxX == host.frame.maxX - 15,
             "Overlay covers native terminal scrollbar")
for i in 0..<100 {
    let frame = NSRect(x: 180 + i, y: 150 + i / 2, width: 300 + i * 7, height: 180 + i * 3)
    host.setFrame(frame, display: true)
    pump(0.04)
    delegate.syncToTerminal()
    let expected = App.coverFrame(from: host.frame)
    precondition(NSEqualRects(overlay.frame, expected), "Host tracking failed: overlay=\(overlay.frame), expected=\(expected), host=\(host.frame)")
    precondition(!overlay.frame.contains(NSPoint(x: host.frame.midX, y: host.frame.maxY - 10)), "Title bar is covered")
    precondition(App.isResizeEdge(NSPoint(x: host.frame.minX + 2, y: host.frame.midY), host: host.frame), "Left native resize routing is missing")
    precondition(App.isResizeEdge(NSPoint(x: host.frame.maxX - 2, y: host.frame.midY), host: host.frame), "Right native resize routing is missing")
    precondition(App.isResizeEdge(NSPoint(x: host.frame.midX, y: host.frame.minY + 2), host: host.frame), "Bottom native resize routing is missing")
}
let cursorBefore = NSEvent.mouseLocation
let desktopHeight = NSScreen.screens.first(where: { $0.frame.origin == .zero })!.frame.height
var routedCorrectly = true
for (point, shouldPassThrough) in [
    (NSPoint(x: host.frame.minX + 2, y: host.frame.midY), true),
    (NSPoint(x: host.frame.maxX - 2, y: host.frame.midY), true),
    (NSPoint(x: host.frame.midX, y: host.frame.minY + 2), true),
    (NSPoint(x: host.frame.midX, y: host.frame.midY), false)
] {
    let moved = CGWarpMouseCursorPosition(CGPoint(x: point.x, y: desktopHeight - point.y))
    pump(0.05)
    delegate.updateMouseRouting()
    routedCorrectly = routedCorrectly && moved == .success && overlay.ignoresMouseEvents == shouldPassThrough
}
CGWarpMouseCursorPosition(CGPoint(x: cursorBefore.x, y: desktopHeight - cursorBefore.y))
delegate.updateMouseRouting()
precondition(routedCorrectly, "Native edge mouse routing failed")
for screen in NSScreen.screens {
    let frame = NSRect(x: screen.visibleFrame.minX + 100, y: screen.visibleFrame.minY + 100, width: 600, height: 400)
    host.setFrame(frame, display: true)
    pump(0.05)
    delegate.syncToTerminal()
    precondition(NSEqualRects(overlay.frame, App.coverFrame(from: host.frame)), "Cross-display tracking failed")
}
host.miniaturize(nil)
pump(0.8)
precondition(host.isMiniaturized, "Host did not minimize")
delegate.syncToTerminal()
precondition(!delegate.finishing && !overlay.isVisible, "Minimize terminated or retained overlay")
host.deminiaturize(nil)
host.makeKeyAndOrderFront(nil)
pump(0.8)
delegate.syncToTerminal()
precondition(overlay.isVisible, "Restore did not show overlay")
host.collectionBehavior = [.fullScreenPrimary]
host.toggleFullScreen(nil)
pump(2.5)
precondition(host.styleMask.contains(.fullScreen), "Host did not enter native fullscreen")
for _ in 0..<50 {
    delegate.syncToTerminal()
    if NSEqualRects(overlay.frame, App.coverFrame(from: host.frame)) { break }
    pump(0.1)
}
precondition(!delegate.finishing, "Fullscreen transition terminated overlay")
precondition(NSEqualRects(overlay.frame, App.coverFrame(from: host.frame)), "Fullscreen tracking failed")
host.toggleFullScreen(nil)
pump(2.5)
precondition(!host.styleMask.contains(.fullScreen), "Host did not exit native fullscreen")
delegate.syncToTerminal()
precondition(NSEqualRects(overlay.frame, App.coverFrame(from: host.frame)), "Fullscreen exit tracking failed")
if let previousApp = previousApp, previousApp.processIdentifier != getpid() {
    previousApp.activate(options: [])
    pump(0.8)
    precondition(NSWorkspace.shared.frontmostApplication?.processIdentifier == previousApp.processIdentifier, "Application switch failed")
    delegate.syncToTerminal()
    precondition(overlay.isVisible && !delegate.finishing, "Background overlay stopped")
    nsapp.activate(ignoringOtherApps: true)
    host.makeKeyAndOrderFront(nil)
    pump(0.8)
    delegate.syncToTerminal()
    precondition(overlay.isVisible, "Returning to host did not restore overlay")
}
let otherHost = NSWindow(contentRect: NSRect(x: 400, y: 300, width: 500, height: 300), styleMask: [.titled, .closable], backing: .buffered, defer: false)
otherHost.makeKeyAndOrderFront(nil)
pump(0.3)
delegate.syncToTerminal()
precondition(overlay.isVisible, "Background window stopped")
let ordered = CGWindowListCopyWindowInfo(.optionOnScreenOnly, kCGNullWindowID) as! [[String: Any]]
let ids = ordered.compactMap { ($0[kCGWindowNumber as String] as? NSNumber)?.intValue }
precondition(ids.firstIndex(of: otherHost.windowNumber)! < ids.firstIndex(of: overlay.windowNumber)!, "Overlay covered the foreground window")
precondition(ids.firstIndex(of: overlay.windowNumber)! < ids.firstIndex(of: host.windowNumber)!, "Overlay fell behind its host: order=\(ids), front=\(NSWorkspace.shared.frontmostApplication?.bundleIdentifier ?? "none")")
otherHost.orderOut(nil)
host.makeKeyAndOrderFront(nil)
pump(0.3)
delegate.syncToTerminal()
precondition(overlay.isVisible, "Returning to the original window did not restore overlay")
let catcher = ClickCatcher(frame: .zero)
var dismissed = false
catcher.onDismiss = { dismissed = true }
func click(_ count: Int) -> NSEvent {
    NSEvent.mouseEvent(with: .leftMouseDown, location: .zero, modifierFlags: [], timestamp: 0, windowNumber: overlay.windowNumber, context: nil, eventNumber: 0, clickCount: count, pressure: 1)!
}
catcher.mouseDown(with: click(1))
precondition(!dismissed, "Single click dismissed video")
catcher.mouseDown(with: click(2))
precondition(dismissed, "Double click did not dismiss")
setenv("SAODEM_OVERLAY_TITLEBAR", "52", 1)
precondition(App.titleBar == 52)
let tiny = App.coverFrame(from: NSRect(x: 0, y: 0, width: 40, height: 70))
precondition(tiny.width == 25 && tiny.height == 18, "Small window cover overflows")
setenv("SAODEM_OVERLAY_HOST", "iTerm2", 1)
unsetenv("SAODEM_OVERLAY_SCROLLBAR_WIDTH")
precondition(App.scrollbarWidth == NSScroller.scrollerWidth(for: .regular, scrollerStyle: .legacy), "iTerm does not preserve its scrollbar by default")
for owner in ["Terminal", "Ghostty", "kitty", "WezTerm", "Warp", "Alacritty"] {
    setenv("SAODEM_OVERLAY_HOST", owner, 1)
    precondition(App.preferredOwners() == [owner], "Explicit terminal host override was ignored")
    precondition(App.scrollbarWidth == NSScroller.scrollerWidth(for: .regular, scrollerStyle: .legacy), "Terminal-specific scrollbar coverage regression")
}
setenv("SAODEM_OVERLAY_SCROLLBAR_WIDTH", "0", 1)
precondition(App.coverFrame(from: host.frame).width == host.frame.width, "Hidden scrollbar cannot disable reserved space")
setenv("SAODEM_OVERLAY_SCROLLBAR_WIDTH", "15", 1)
setenv("SAODEM_OVERLAY_HOST", "Terminal", 1)
let mediaURL = URL(fileURLWithPath: CommandLine.arguments[1]).appendingPathComponent("fixture.mp4")
let writer = try AVAssetWriter(outputURL: mediaURL, fileType: .mp4)
let input = AVAssetWriterInput(mediaType: .video, outputSettings: [AVVideoCodecKey: AVVideoCodecType.h264, AVVideoWidthKey: 640, AVVideoHeightKey: 360])
let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: nil)
writer.add(input)
precondition(writer.startWriting())
writer.startSession(atSourceTime: .zero)
var buffer: CVPixelBuffer?
precondition(CVPixelBufferCreate(kCFAllocatorDefault, 640, 360, kCVPixelFormatType_32BGRA, nil, &buffer) == kCVReturnSuccess)
CVPixelBufferLockBaseAddress(buffer!, [])
memset(CVPixelBufferGetBaseAddress(buffer!), 128, CVPixelBufferGetDataSize(buffer!))
CVPixelBufferUnlockBaseAddress(buffer!, [])
for i in 0..<2 {
    while !input.isReadyForMoreMediaData { Thread.sleep(forTimeInterval: 0.01) }
    precondition(adaptor.append(buffer!, withPresentationTime: CMTime(value: Int64(i * 10), timescale: 1)))
}
input.markAsFinished()
let finished = DispatchSemaphore(value: 0)
writer.finishWriting { finished.signal() }
precondition(finished.wait(timeout: .now() + 10) == .success && writer.status == .completed)
let movie = AVPlayer(url: mediaURL)
let video = App.makeVideoView(player: movie, frame: overlay.contentView!.bounds)
overlay.contentView!.addSubview(video)
delegate.videoView = video
video.autoresizingMask = []
movie.play()
host.setFrame(NSRect(x: 200, y: 200, width: 700, height: 450), display: true)
pump(0.1)
delegate.syncToTerminal()
delegate.lastSync = ProcessInfo.processInfo.systemUptime + 10
host.setFrame(NSRect(x: 480, y: 260, width: 700, height: 450), display: true)
pump(0.05)
let dragEvent = NSEvent.mouseEvent(with: .leftMouseDragged, location: .zero, modifierFlags: [], timestamp: 0, windowNumber: host.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: 1)!
delegate.handleMouse(dragEvent)
precondition(NSEqualRects(overlay.frame, App.coverFrame(from: host.frame)), "Drag event waited for polling before updating overlay")
let stationary = host.frame
delegate.lastHostFrame = stationary
let stationaryStart = NSPoint(x: stationary.maxX - 2, y: stationary.midY)
delegate.beginResize(at: stationaryStart)
for offset in [20, 200, 800, -200] {
    CGWarpMouseCursorPosition(CGPoint(x: stationaryStart.x + CGFloat(offset), y: desktopHeight - stationaryStart.y))
    delegate.applyGeometry(host: stationary)
    precondition(NSEqualRects(overlay.frame, App.coverFrame(from: stationary)), "Edge click without resize created an external black guard")
}
CGWarpMouseCursorPosition(CGPoint(x: cursorBefore.x, y: desktopHeight - cursorBefore.y))
delegate.endResize()
delegate.applyGeometry(host: stationary)
precondition(NSEqualRects(overlay.frame, App.coverFrame(from: stationary)), "Released edge click retained a black guard")
for bottom in [false, true] {
    let initial = host.frame
    let start = bottom ? NSPoint(x: initial.midX, y: initial.minY + 2) : NSPoint(x: initial.maxX - 2, y: initial.midY)
    delegate.lastHostFrame = initial
    delegate.beginResize(at: start)
    for step in 1...40 {
        let change = CGFloat(step * 3)
        let target = bottom ? NSRect(x: initial.minX, y: initial.minY - change, width: initial.width, height: initial.height + change)
                            : NSRect(x: initial.minX, y: initial.minY, width: initial.width + change, height: initial.height)
        host.setFrame(target, display: true)
        delegate.applyGeometry(host: host.frame)
        let body = App.coverFrame(from: host.frame)
        precondition(NSEqualRects(overlay.convertToScreen(video.frame), body), "Video lagged behind native bottom/right resize")
        precondition(NSEqualRects(overlay.frame, body), "Resize overlay extends beyond host")
        precondition(video.videoLayer.animationKeys()?.isEmpty ?? true, "Resize started an implicit animation")
        pump(0.003)
    }
    delegate.endResize()
    pump(0.15)
    delegate.applyGeometry(host: host.frame)
    precondition(NSEqualRects(overlay.frame, App.coverFrame(from: host.frame)), "Resize guard did not settle")
}
for size in [NSSize(width: 640, height: 360), NSSize(width: 350, height: 600), NSSize(width: 900, height: 300)] {
    overlay.setContentSize(size)
    video.frame = overlay.contentView!.bounds
    pump(0.5)
    let displayed = video.videoBounds
    precondition(displayed.width > 0 && displayed.height > 0, "Video did not decode")
    precondition(abs(displayed.width / displayed.height - 640.0 / 360.0) < 0.01, "Video aspect ratio changed")
    precondition(video.bounds.insetBy(dx: -1, dy: -1).contains(displayed), "Video frame was cropped")
    precondition(abs(displayed.minY - video.bounds.minY) < 1, "Contain video left a bottom black bar")
}
for size in [NSSize(width: 350, height: 600), NSSize(width: 900, height: 300), NSSize(width: 640, height: 360)] {
    video.videoLayer.videoGravity = .resizeAspectFill
    overlay.setContentSize(size)
    video.applyFrame(overlay.contentView!.bounds)
    pump(0.2)
    precondition(video.videoBounds.insetBy(dx: -1, dy: -1).contains(video.bounds), "Cover video left black bars")
}
for gravity in [AVLayerVideoGravity.resize, .resizeAspectFill] {
    video.videoLayer.videoGravity = gravity
    host.setFrame(NSRect(x: 200, y: 200, width: 500, height: 400), display: true)
    delegate.applyGeometry(host: host.frame)
    pump(0.3)
    let before = video.videoBounds
    host.setFrame(NSRect(x: 200, y: 0, width: 500, height: 600), display: true)
    delegate.applyGeometry(host: host.frame)
    pump(0.3)
    precondition(video.videoBounds.height > before.height + 100, "Decoded video did not grow during bottom resize")
    precondition(NSEqualRects(overlay.frame, App.coverFrame(from: host.frame)), "Bottom resize added an external guard")
}
video.videoLayer.videoGravity = .resizeAspect
movie.pause()
movie.seek(to: .zero)
pump(0.2)
delegate.player = movie
delegate.syncToTerminal()
movie.play()
pump(0.2)
precondition(movie.rate > 0, "Test video did not start")
nsapp.activate(ignoringOtherApps: true)
host.makeKeyAndOrderFront(nil)
pump(0.1)
delegate.syncToTerminal()
let closeButton = host.standardWindowButton(.closeButton)!
let closeBounds = closeButton.convert(closeButton.bounds, to: nil)
let closePoint = host.convertPoint(toScreen: NSPoint(x: closeBounds.midX, y: closeBounds.midY))
precondition(App.isCloseButton(closePoint, host: host.frame), "Native close button does not match early-close routing")
let minimizeButton = host.standardWindowButton(.miniaturizeButton)!
let minimizeBounds = minimizeButton.convert(minimizeButton.bounds, to: nil)
let minimizePoint = host.convertPoint(toScreen: NSPoint(x: minimizeBounds.midX, y: minimizeBounds.midY))
precondition(!App.isCloseButton(minimizePoint, host: host.frame), "Minimize is mistaken for close")
let closeHost = App.hostWindowState(forWindowID: CGWindowID(host.windowNumber))!
delegate.requestClose(waitingForMouseUp: true)
precondition(host.isVisible && !overlay.isVisible && movie.isMuted && movie.rate == 0, "Close intent waits for host destruction before stopping playback")
precondition(delegate.shouldSuspendForClose(host: closeHost, mousePressed: true, pointer: closePoint), "Held close button resumed playback")
precondition(!delegate.shouldSuspendForClose(host: closeHost, mousePressed: false, pointer: NSPoint(x: host.frame.midX, y: host.frame.midY)), "Cancelled close click retained suspension")
delegate.syncToTerminal()
precondition(overlay.isVisible && movie.rate > 0 && !movie.isMuted, "Cancelled close did not restore video and sound")
let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: CGPoint(x: closePoint.x, y: desktopHeight - closePoint.y), mouseButton: .left)!
down.setIntegerValueField(.mouseEventWindowUnderMousePointerThatCanHandleThisEvent, value: Int64(host.windowNumber))
delegate.handleMouse(NSEvent(cgEvent: down)!)
precondition(host.isVisible && !overlay.isVisible && movie.isMuted, "Close mouse event did not preempt host closure")
let cancelledUp = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: CGPoint(x: host.frame.midX, y: desktopHeight - host.frame.midY), mouseButton: .left)!
delegate.handleMouse(NSEvent(cgEvent: cancelledUp)!)
delegate.syncToTerminal()
precondition(overlay.isVisible && movie.rate > 0, "Mouse release outside close button did not restore playback")
let confirmation = NSWindow(contentRect: NSRect(x: 300, y: 300, width: 350, height: 150), styleMask: [.titled], backing: .buffered, defer: false)
confirmation.level = .modalPanel
confirmation.makeKeyAndOrderFront(nil)
delegate.requestClose(waitingForMouseUp: false)
pump(0.1)
precondition(delegate.shouldSuspendForClose(host: closeHost, now: ProcessInfo.processInfo.systemUptime + 1, mousePressed: false), "Close confirmation resumed playback before a decision")
confirmation.orderOut(nil)
host.makeKeyAndOrderFront(nil)
pump(0.1)
precondition(!delegate.shouldSuspendForClose(host: closeHost, now: ProcessInfo.processInfo.systemUptime + 1, mousePressed: false), "Cancelled confirmation did not clear close intent")
delegate.syncToTerminal()
for (code, flags, expected) in [(UInt16(13), NSEvent.ModifierFlags.command, true), (12, .command, true), (46, .command, false), (4, .command, false), (12, [.command, .control], false), (13, [], false)] {
    let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: flags, timestamp: 0, windowNumber: host.windowNumber, context: nil, characters: "", charactersIgnoringModifiers: "", isARepeat: false, keyCode: code)!
    precondition(App.isHostCloseKey(event) == expected, "Close shortcut classification failed")
}
if let previousApp = previousApp {
    let before = movie.currentTime().seconds
    previousApp.activate(options: [])
    pump(0.4)
    delegate.syncToTerminal()
    pump(0.4)
    precondition(movie.rate > 0 && movie.currentTime().seconds > before + 0.3, "Occluded video stopped playing")
    nsapp.activate(ignoringOtherApps: true)
    host.makeKeyAndOrderFront(nil)
    pump(0.2)
}
host.orderOut(nil)
pump(0.6)
delegate.lastSync = ProcessInfo.processInfo.systemUptime + 10
delegate.tick()
precondition(movie.rate == 0, "Hidden video continued playing audio")
precondition(movie.isMuted, "Hidden host did not immediately mute queued audio")
precondition(!overlay.isVisible && overlay.alphaValue == 0, "Host visibility waited for geometry polling")
host.makeKeyAndOrderFront(nil)
pump(0.3)
delegate.syncToTerminal()
precondition(movie.rate > 0, "Returning to the host did not resume video")
precondition(!movie.isMuted && overlay.alphaValue == 1, "Returning host retained forced silence or transparency")
delegate.setPresented(false)
delegate.playbackPrepared = false
delegate.syncToTerminal()
precondition(movie.rate == 0 && movie.isMuted, "Unprepared playback started audio")
delegate.preparePlayback()
pump(0.5)
precondition(delegate.playbackPrepared && movie.rate > 0 && !movie.isMuted, "Prepared playback did not start")
precondition(movie.volume > 0.99, "Audio fade did not reach normal volume")
delegate.setPresented(false)
delegate.syncToTerminal()
precondition(movie.volume == 0, "Playback resume skipped the audio fade")
delegate.setPresented(false)
pump(0.2)
precondition(movie.isMuted && movie.rate == 0 && delegate.audioFadeTimer == nil, "Audio fade outlived hidden playback")
delegate.syncToTerminal()
delegate.playbackMuted = true
delegate.setPresented(false)
delegate.syncToTerminal()
precondition(movie.isMuted, "Resume ignored the configured sound setting")
delegate.playbackMuted = false
delegate.setPresented(false)
delegate.syncToTerminal()
let primary = NSScreen.screens.first(where: { $0.frame.origin == .zero })!.frame.height
let converted = App.quartzToCocoa(CGRect(x: -500, y: -200, width: 400, height: 300))
precondition(converted.minX == -500 && converted.minY == primary - 100)
host.orderOut(nil)
pump(0.6)
precondition(App.hostWindowState(forWindowID: CGWindowID(host.windowNumber))?.isOnscreen != true)
delegate.syncToTerminal()
precondition(!delegate.finishing && !overlay.isVisible, "Hidden host terminated or retained overlay")
previousApp?.activate(options: [])
print("PASS: 100 real host moves/resizes; native title and edge access; click dismissal; small-window and display coordinates")
"""


@unittest.skipUnless(sys.platform == 'darwin' and shutil.which('swiftc') and os.environ.get('SAODEM_GUI_TESTS') != 'off',
                     'Requires a macOS desktop and swiftc')
class NativeWindowTest(unittest.TestCase):
    def test_native_window_tracking_and_interaction(self):
        source = (ROOT / 'saodem/assets/PlayOverlay.swift').read_text()
        definitions = source.split('let args = CommandLine.arguments')[0]
        with tempfile.TemporaryDirectory() as directory:
            swift = Path(directory) / 'check.swift'
            binary = Path(directory) / 'check'
            swift.write_text(definitions + HARNESS)
            compiled = subprocess.run(
                ['swiftc', '-o', str(binary), str(swift), '-framework', 'AppKit',
                 '-framework', 'AVFoundation', '-framework', 'QuartzCore'],
                capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            checked = subprocess.run([str(binary), directory], capture_output=True, text=True, timeout=45)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertIn('PASS:', checked.stdout)
