import AppKit
import AVFoundation
import CoreGraphics
import QuartzCore
import Darwin

final class KeyableWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
    override func constrainFrameRect(_ frameRect: NSRect, to screen: NSScreen?) -> NSRect { frameRect }
}

final class VideoView: NSView {
    let videoLayer = AVPlayerLayer()
    override func makeBackingLayer() -> CALayer {
        let backing = CALayer()
        let fit = ProcessInfo.processInfo.environment["SAODEM_VIDEO_FIT"] ?? "cover"
        videoLayer.videoGravity = fit == "stretch" ? .resize : fit == "cover" ? .resizeAspectFill : .resizeAspect
        videoLayer.actions = ["bounds": NSNull(), "position": NSNull()]
        backing.addSublayer(videoLayer)
        return backing
    }
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
    }
    required init?(coder: NSCoder) {
        super.init(coder: coder)
        wantsLayer = true
    }
    var player: AVPlayer? {
        get { videoLayer.player }
        set { videoLayer.player = newValue; layoutVideo() }
    }
    override func layout() {
        super.layout()
        layoutVideo()
    }
    func layoutVideo() {
        var rect = bounds
        if videoLayer.videoGravity == .resizeAspect,
           let size = player?.currentItem?.presentationSize, size.width > 0, size.height > 0 {
            let scale = min(bounds.width / size.width, bounds.height / size.height)
            rect.size = NSSize(width: size.width * scale, height: size.height * scale)
            rect.origin.x += (bounds.width - rect.width) / 2
        }
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        videoLayer.frame = rect
        CATransaction.commit()
        videoLayer.layoutIfNeeded()
    }
    func applyFrame(_ rect: NSRect) {
        frame = rect
        layoutVideo()
    }
}

final class ClickCatcher: NSView {
    var onDismiss: (() -> Void)?
    var onMouseMoved: (() -> Void)?
    private var mouseTracking: NSTrackingArea?
    override func updateTrackingAreas() {
        if let area = mouseTracking { removeTrackingArea(area) }
        let area = NSTrackingArea(rect: .zero,
                                 options: [.mouseMoved, .mouseEnteredAndExited, .activeAlways, .inVisibleRect],
                                 owner: self, userInfo: nil)
        addTrackingArea(area)
        mouseTracking = area
        super.updateTrackingAreas()
    }
    override func mouseMoved(with event: NSEvent) { onMouseMoved?() }
    override func mouseEntered(with event: NSEvent) { onMouseMoved?() }
    override func mouseExited(with event: NSEvent) { onMouseMoved?() }
    override var acceptsFirstResponder: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event: NSEvent) { if event.clickCount >= 2 { onDismiss?() } }
    override func rightMouseDown(with event: NSEvent) {}
    override func otherMouseDown(with event: NSEvent) {}
    override func keyDown(with event: NSEvent) {
        if App.isDismissKey(event) { onDismiss?() }
    }
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        if App.isDismissKey(event) { onDismiss?(); return true }
        return super.performKeyEquivalent(with: event)
    }
}

struct HostWindowState {
    let frame: NSRect
    let ownerPID: pid_t
    let isOnscreen: Bool
}

struct CloseIntent {
    var waitingForMouseUp: Bool
    var resumeAfter: TimeInterval
}

struct VideoSequence {
    let opening: AVPlayerItem
    let transition: AVPlayerItem
    let loop: AVPlayerItem
}

final class App: NSObject, NSApplicationDelegate {
    let path: String
    let parentPID: pid_t
    var window: KeyableWindow?
    var player: AVPlayer?
    var loopItem: AVPlayerItem?
    var transitionItem: AVPlayerItem?
    var openingItem: AVPlayerItem?
    var playbackMuted = false
    var playbackPrepared = true
    var preparingPlayback = false
    var audioFadeTimer: Timer?
    var videoView: VideoView?
    var clickCatcher: ClickCatcher?
    var isResizing = false
    var settleUntil: TimeInterval = 0
    var lastSync: TimeInterval = 0
    var previousMousePressed = false
    var playbackActivity: NSObjectProtocol?
    var endObserver: NSObjectProtocol?
    var failureObserver: NSObjectProtocol?
    var currentItemObserver: NSKeyValueObservation?
    var itemStatusObserver: NSKeyValueObservation?
    var trackTimer: Timer?
    var parentExitSource: DispatchSourceProcess?
    var hostExitSource: DispatchSourceProcess?
    var localKeyMonitor: Any?
    var globalKeyMonitor: Any?
    var globalMouseMonitor: Any?
    var lastHostFrame: NSRect?
    var lockedWindowID: CGWindowID?
    var finishing = false
    var isPresented = false
    var closeIntent: CloseIntent?

    static let resizeGrip: CGFloat = 8
    static var titleBar: CGFloat {
        let content = NSRect(x: 0, y: 0, width: 100, height: 100)
        let native = NSWindow.frameRect(forContentRect: content, styleMask: [.titled]).height - content.height
        let fallback = preferredOwners().contains("Terminal") ? Double(native) : 28
        let value = ProcessInfo.processInfo.environment["SAODEM_OVERLAY_TITLEBAR"].flatMap(Double.init)
            .flatMap { $0.isFinite ? $0 : nil } ?? fallback
        return CGFloat(max(0, min(120, value)))
    }

    static var scrollbarWidth: CGFloat {
        let native = NSScroller.scrollerWidth(for: .regular, scrollerStyle: .legacy)
        let fallback = Double(native)
        let value = ProcessInfo.processInfo.environment["SAODEM_OVERLAY_SCROLLBAR_WIDTH"].flatMap(Double.init)
            .flatMap { $0.isFinite ? $0 : nil } ?? fallback
        return CGFloat(max(0, min(80, value)))
    }

    init(path: String) {
        self.path = path
        self.parentPID = ProcessInfo.processInfo.environment["SAODEM_OVERLAY_WATCH_PID"]
            .flatMap(Int32.init).flatMap { $0 > 1 ? $0 : nil } ?? getppid()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        guard FileManager.default.fileExists(atPath: path) else {
            fputs("saodem-player: file not found\n", stderr)
            Darwin.exit(1)
        }

        var live = Self.frontTerminalWindow()
        if live == nil {
            for _ in 0..<10 {
                Thread.sleep(forTimeInterval: 0.15)
                live = Self.frontTerminalWindow()
                if live != nil { break }
            }
        }
        guard let live = live else {
            fputs("saodem-player: host terminal window is unavailable\n", stderr)
            Darwin.exit(1)
        }
        lockedWindowID = live.0
        let frame = Self.coverFrame(from: live.1)

        let win = KeyableWindow(
            contentRect: frame,
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        win.isOpaque = false
        win.backgroundColor = .clear
        win.hasShadow = false
        win.level = .normal
        win.hidesOnDeactivate = false
        win.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        win.isMovable = false
        win.acceptsMouseMovedEvents = true
        win.setFrame(frame, display: true)

        let root = NSView(frame: NSRect(origin: .zero, size: frame.size))
        root.wantsLayer = true
        root.layer?.backgroundColor = NSColor.black.cgColor
        root.layer?.masksToBounds = true
        root.layer?.maskedCorners = [.layerMinXMinYCorner, .layerMaxXMinYCorner]
        root.autoresizingMask = [.width, .height]
        win.contentView = root
        self.window = win

        let url = URL(fileURLWithPath: path)
        var item = AVPlayerItem(url: url)
        if let loopPath = ProcessInfo.processInfo.environment["SAODEM_OVERLAY_LOOP"],
           FileManager.default.fileExists(atPath: loopPath) {
            let loopURL = URL(fileURLWithPath: loopPath)
            if let sequence = Self.blendedSequence(openingURL: url, loopURL: loopURL) {
                item = sequence.opening
                transitionItem = sequence.transition
                loopItem = sequence.loop
            } else {
                fputs("saodem-player: using direct playback without crossfade\n", stderr)
                loopItem = AVPlayerItem(url: loopURL)
            }
        }
        let player = AVQueuePlayer(items: [item])
        player.automaticallyWaitsToMinimizeStalling = true
        player.isMuted = ProcessInfo.processInfo.environment["SAODEM_SOUND"]
            .map { ["0", "off", "no", "false"].contains($0.lowercased()) } ?? false
        playbackMuted = player.isMuted
        player.isMuted = true
        player.volume = 0
        playbackPrepared = false

        let video = Self.makeVideoView(player: player, frame: root.bounds)
        video.autoresizingMask = []
        videoView = video

        let catcher = ClickCatcher(frame: root.bounds)
        catcher.autoresizingMask = [.width, .height]
        catcher.wantsLayer = true
        catcher.layer?.backgroundColor = NSColor.clear.cgColor
        catcher.onDismiss = { [weak self] in self?.finish() }
        catcher.onMouseMoved = { [weak self] in self?.updateMouseRouting() }
        clickCatcher = catcher

        root.addSubview(video)
        root.addSubview(catcher)
        win.makeFirstResponder(catcher)

        self.player = player
        enqueueLoop(after: item)

        endObserver = NotificationCenter.default.addObserver(
            forName: .AVPlayerItemDidPlayToEndTime,
            object: item,
            queue: .main
        ) { [weak self] _ in
            if self?.loopItem == nil { self?.finish() }
        }

        failureObserver = NotificationCenter.default.addObserver(
            forName: .AVPlayerItemFailedToPlayToEndTime, object: nil, queue: .main
        ) { [weak self] notification in
            guard let self = self, let failed = notification.object as? AVPlayerItem,
                  failed === self.player?.currentItem else { return }
            self.finish()
        }
        observePlayer()

        localKeyMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            if App.isDismissKey(event) { self?.finish(); return nil }
            return event
        }
        globalKeyMonitor = NSEvent.addGlobalMonitorForEvents(matching: .keyDown) { [weak self] event in
            guard let self = self, let id = self.lockedWindowID,
                  let host = Self.hostWindowState(forWindowID: id), host.isOnscreen,
                  NSWorkspace.shared.frontmostApplication?.processIdentifier == host.ownerPID else { return }
            let targetsHost = Self.frontWindowID(ownerPID: host.ownerPID) == id
            if Self.isHostCloseKey(event) && (targetsHost || event.keyCode == 12) {
                self.requestClose(waitingForMouseUp: false)
            } else if targetsHost && App.isDismissKey(event) { self.finish() }
        }

        globalMouseMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDown, .leftMouseDragged, .leftMouseUp]) { [weak self] event in
            self?.handleMouse(event)
        }
        playbackActivity = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep,
                                                                reason: "Video playback and terminal tracking")
        syncToTerminal()

        parentExitSource = watchExit(of: parentPID)
        if let id = lockedWindowID, let host = Self.hostWindowState(forWindowID: id) {
            hostExitSource = watchExit(of: host.ownerPID)
        }

        let timer = Timer(timeInterval: 1.0 / 240.0, repeats: true) { [weak self] _ in
            self?.tick()
        }
        RunLoop.main.add(timer, forMode: .common)
        trackTimer = timer

        if loopItem == nil {
            DispatchQueue.main.asyncAfter(deadline: .now() + 90.0) { [weak self] in
                self?.finish()
            }
        }
    }

    static func makeVideoView(player: AVPlayer, frame: NSRect) -> VideoView {
        let video = VideoView(frame: frame)
        video.player = player
        video.autoresizingMask = [.width, .height]
        return video
    }

    func observePlayer() {
        currentItemObserver = player?.observe(\.currentItem, options: [.initial, .new]) { [weak self] player, _ in
            guard let item = player.currentItem else { return }
            DispatchQueue.main.async {
                guard let self = self, item === self.player?.currentItem else { return }
                self.replenishLoop(for: item)
                self.observeItem(item)
            }
        }
    }

    func observeItem(_ item: AVPlayerItem) {
        itemStatusObserver = item.observe(\.status, options: [.initial, .new]) { [weak self] item, _ in
            if item.status == .failed {
                DispatchQueue.main.async { self?.finish() }
            } else if item.status == .readyToPlay {
                DispatchQueue.main.async { self?.preparePlayback() }
            }
        }
    }

    static let transitionDuration = CMTime(seconds: 0.15, preferredTimescale: 600)

    static func blendedSequence(openingURL: URL, loopURL: URL) -> VideoSequence? {
        let opening = AVURLAsset(url: openingURL)
        let loop = AVURLAsset(url: loopURL)
        guard let firstVideo = opening.tracks(withMediaType: .video).first,
              let loopVideo = loop.tracks(withMediaType: .video).first,
              firstVideo.timeRange.duration.seconds > 0.3, loopVideo.timeRange.duration.seconds > 0.3 else { return nil }
        let loopRange = CMTimeRange(start: transitionDuration,
                                   duration: CMTimeSubtract(loopVideo.timeRange.duration, transitionDuration))
        let transitionStart = CMTimeSubtract(CMTimeRangeGetEnd(firstVideo.timeRange), transitionDuration)
        let transitionRange = CMTimeRange(start: transitionStart, duration: transitionDuration)
        guard let transition = blendedItem(base: firstVideo, range: transitionRange,
                                           audio: opening.tracks(withMediaType: .audio).first, incoming: loopVideo),
              let repeated = blendedItem(base: loopVideo, range: loopRange, audio: nil, incoming: loopVideo) else { return nil }
        let first = AVPlayerItem(asset: opening)
        first.forwardPlaybackEndTime = transitionStart
        return VideoSequence(opening: first, transition: transition, loop: repeated)
    }

    static func blendedItem(base: AVAssetTrack, range: CMTimeRange, audio: AVAssetTrack?, incoming: AVAssetTrack) -> AVPlayerItem? {
        let composition = AVMutableComposition()
        guard let outgoingTrack = composition.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid),
              let incomingTrack = composition.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid) else { return nil }
        let overlapStart = CMTimeSubtract(range.duration, transitionDuration)
        do {
            try outgoingTrack.insertTimeRange(range, of: base, at: .zero)
            try incomingTrack.insertTimeRange(CMTimeRange(start: incoming.timeRange.start, duration: transitionDuration),
                                             of: incoming, at: overlapStart)
            var audioMix: AVMutableAudioMix?
            if let audio = audio,
               let audioTrack = composition.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid) {
                let duration = CMTimeMinimum(range.duration, CMTimeSubtract(CMTimeRangeGetEnd(audio.timeRange), range.start))
                if duration > .zero {
                    try audioTrack.insertTimeRange(CMTimeRange(start: range.start, duration: duration), of: audio, at: .zero)
                }
                let parameters = AVMutableAudioMixInputParameters(track: audioTrack)
                parameters.setVolumeRamp(fromStartVolume: 1, toEndVolume: 0,
                                         timeRange: CMTimeRange(start: overlapStart, duration: transitionDuration))
                audioMix = AVMutableAudioMix()
                audioMix?.inputParameters = [parameters]
            }
            let outgoing = AVMutableVideoCompositionLayerInstruction(assetTrack: outgoingTrack)
            outgoing.setTransform(base.preferredTransform, at: .zero)
            let incomingLayer = AVMutableVideoCompositionLayerInstruction(assetTrack: incomingTrack)
            incomingLayer.setTransform(incoming.preferredTransform, at: overlapStart)
            incomingLayer.setOpacityRamp(fromStartOpacity: 0, toEndOpacity: 1,
                                         timeRange: CMTimeRange(start: overlapStart, duration: transitionDuration))
            let body = AVMutableVideoCompositionInstruction()
            body.timeRange = CMTimeRange(start: .zero, duration: overlapStart)
            body.layerInstructions = [outgoing]
            let blend = AVMutableVideoCompositionInstruction()
            blend.timeRange = CMTimeRange(start: overlapStart, duration: transitionDuration)
            blend.layerInstructions = [incomingLayer, outgoing]
            let video = AVMutableVideoComposition()
            let dimensions = CGRect(origin: .zero, size: base.naturalSize).applying(base.preferredTransform)
            video.renderSize = NSSize(width: abs(dimensions.width), height: abs(dimensions.height))
            video.frameDuration = CMTime(value: 1, timescale: 30)
            video.instructions = overlapStart > .zero ? [body, blend] : [blend]
            let item = AVPlayerItem(asset: composition)
            item.videoComposition = video
            item.audioMix = audioMix
            return item
        } catch {
            fputs("saodem-player: crossfade setup failed: \(error.localizedDescription)\n", stderr)
            return nil
        }
    }

    func enqueueLoop(after item: AVPlayerItem) {
        openingItem = item
        guard let template = loopItem, let queue = player as? AVQueuePlayer else { return }
        if let transition = transitionItem { queue.insert(transition, after: item) }
        for _ in 0..<3 { queue.insert(template.copy() as! AVPlayerItem, after: queue.items().last) }
    }

    func replenishLoop(for item: AVPlayerItem) {
        guard item !== openingItem, let template = loopItem, let queue = player as? AVQueuePlayer else { return }
        while queue.items().count < 3 {
            queue.insert(template.copy() as! AVPlayerItem, after: queue.items().last)
        }
    }

    func preparePlayback() {
        guard !finishing, !preparingPlayback, !playbackPrepared, let player = player else { return }
        preparingPlayback = true
        player.preroll(atRate: 1) { [weak self] ready in
            DispatchQueue.main.async {
                guard let self = self, !self.finishing else { return }
                self.preparingPlayback = false
                self.playbackPrepared = ready || self.player?.currentItem?.status == .readyToPlay
                if self.isPresented { self.startPlayback() }
            }
        }
    }

    func startPlayback() {
        guard isPresented, playbackPrepared, !finishing, closeIntent == nil, let player = player else { return }
        audioFadeTimer?.invalidate()
        audioFadeTimer = nil
        player.volume = playbackMuted ? 1 : 0
        player.isMuted = playbackMuted
        player.play()
        if playbackMuted { return }
        let started = ProcessInfo.processInfo.systemUptime
        let timer = Timer(timeInterval: 0.01, repeats: true) { [weak self] timer in
            guard let self = self, self.isPresented, !self.finishing, self.closeIntent == nil else {
                timer.invalidate()
                return
            }
            let progress = min(1, (ProcessInfo.processInfo.systemUptime - started) / 0.12)
            self.player?.volume = Float(progress)
            if progress >= 1 {
                timer.invalidate()
                self.audioFadeTimer = nil
            }
        }
        audioFadeTimer = timer
        RunLoop.main.add(timer, forMode: .common)
    }

    func tick() {
        if finishing { return }
        let host = lockedWindowID.flatMap { Self.hostWindowState(forWindowID: $0) }
        if lockedWindowID != nil && host?.isOnscreen != true {
            setPresented(false)
            return
        }
        let pressed = NSEvent.pressedMouseButtons & 1 != 0
        if pressed && !previousMousePressed, let host = host, let id = lockedWindowID,
           NSWorkspace.shared.frontmostApplication?.processIdentifier == host.ownerPID,
           Self.frontWindowID(ownerPID: host.ownerPID) == id,
           Self.isCloseButton(NSEvent.mouseLocation, host: host.frame) {
            requestClose(waitingForMouseUp: true)
        }
        if let host = host, shouldSuspendForClose(host: host) {
            previousMousePressed = pressed
            setPresented(false)
            return
        }
        if pressed && !previousMousePressed && !isResizing,
           let host = lastHostFrame, let id = lockedWindowID,
           let state = Self.hostWindowState(forWindowID: id),
           NSWorkspace.shared.frontmostApplication?.processIdentifier == state.ownerPID,
           Self.frontWindowID(ownerPID: state.ownerPID) == id,
           Self.isResizeEdge(NSEvent.mouseLocation, host: host), window?.ignoresMouseEvents == true {
            beginResize(at: NSEvent.mouseLocation)
        }
        previousMousePressed = pressed
        if isResizing && !pressed { endResize() }
        let interval = Self.trackingInterval(mousePressed: pressed, resizing: isResizing, settling: ProcessInfo.processInfo.systemUptime < settleUntil)
        if ProcessInfo.processInfo.systemUptime - lastSync >= interval { syncToTerminal(host: host) }
    }

    func watchExit(of pid: pid_t) -> DispatchSourceProcess? {
        guard pid > 1 else { return nil }
        let source = DispatchSource.makeProcessSource(identifier: pid, eventMask: [.exit], queue: .main)
        source.setEventHandler { [weak self] in self?.finish() }
        source.resume()
        return source
    }

    static func trackingInterval(mousePressed: Bool, resizing: Bool, settling: Bool) -> TimeInterval {
        return mousePressed || resizing || settling ? 1.0 / 240.0 : 1.0 / 60.0
    }

    func beginResize(at point: NSPoint) {
        guard let host = lastHostFrame, Self.isResizeEdge(point, host: host) else { return }
        isResizing = true
        window?.ignoresMouseEvents = true
    }

    func endResize() {
        if !isResizing { return }
        isResizing = false
        settleUntil = ProcessInfo.processInfo.systemUptime + 0.12
    }

    func handleMouse(_ event: NSEvent) {
        let pointer = event.cgEvent.map { Self.quartzToCocoa(NSRect(origin: $0.location, size: .zero)).origin } ?? NSEvent.mouseLocation
        if event.type == .leftMouseDown {
            let target = event.cgEvent?.getIntegerValueField(.mouseEventWindowUnderMousePointerThatCanHandleThisEvent) ?? 0
            if target == Int64(lockedWindowID ?? 0), target != 0 {
                if let host = lastHostFrame, Self.isCloseButton(pointer, host: host) {
                    requestClose(waitingForMouseUp: true)
                    return
                } else { beginResize(at: NSEvent.mouseLocation) }
                syncToTerminal()
            }
        } else if event.type == .leftMouseUp {
            if var intent = closeIntent, intent.waitingForMouseUp, let host = lastHostFrame {
                if Self.isCloseButton(pointer, host: host) {
                    intent.waitingForMouseUp = false
                    intent.resumeAfter = ProcessInfo.processInfo.systemUptime + 0.35
                    closeIntent = intent
                } else { closeIntent = nil }
            }
            endResize()
        }
        if event.type == .leftMouseDragged { syncToTerminal() }
        updateMouseRouting()
    }

    func requestClose(waitingForMouseUp: Bool) {
        closeIntent = CloseIntent(waitingForMouseUp: waitingForMouseUp,
                                  resumeAfter: ProcessInfo.processInfo.systemUptime + 0.35)
        setPresented(false)
    }

    func shouldSuspendForClose(host: HostWindowState,
                               now: TimeInterval = ProcessInfo.processInfo.systemUptime,
                               mousePressed: Bool = NSEvent.pressedMouseButtons & 1 != 0,
                               pointer: NSPoint = NSEvent.mouseLocation) -> Bool {
        guard var intent = closeIntent else { return false }
        if intent.waitingForMouseUp {
            if mousePressed { return true }
            if !Self.isCloseButton(pointer, host: host.frame) {
                closeIntent = nil
                return false
            }
            intent.waitingForMouseUp = false
            intent.resumeAfter = now + 0.35
            closeIntent = intent
        }
        if now < intent.resumeAfter { return true }
        if NSWorkspace.shared.frontmostApplication?.processIdentifier == host.ownerPID,
           Self.frontWindowID(ownerPID: host.ownerPID, excluding: window?.windowNumber, includingPanels: true) == lockedWindowID {
            closeIntent = nil
            return false
        }
        return true
    }

    static func isCloseButton(_ pointer: NSPoint, host: NSRect) -> Bool {
        if isFullscreen(host) { return false }
        return NSRect(x: host.minX + 7, y: host.maxY - 25, width: 18, height: 18).contains(pointer)
    }

    static func isHostCloseKey(_ event: NSEvent) -> Bool {
        let flags = event.modifierFlags
        guard flags.contains(.command), !flags.contains(.control), !flags.contains(.option) else { return false }
        return event.keyCode == 13 || (event.keyCode == 12 && !flags.contains(.shift))
    }

    func applyGeometry(host: NSRect) {
        guard let win = window, let root = win.contentView else { return }
        let body = Self.coverFrame(from: host)
        let now = ProcessInfo.processInfo.systemUptime
        let cover = body.integral
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if !NSEqualRects(win.frame, cover) { win.setFrame(cover, display: false, animate: false) }
        let actualCover = win.frame
        root.frame = NSRect(origin: .zero, size: actualCover.size)
        root.layer?.maskedCorners = Self.scrollbarWidth > 0 ? [.layerMinXMinYCorner] : [.layerMinXMinYCorner, .layerMaxXMinYCorner]
        root.layer?.cornerRadius = isResizing || now < settleUntil || Self.isFullscreen(host) ? 0 : 12
        root.layoutSubtreeIfNeeded()
        let local = NSRect(x: body.minX - actualCover.minX, y: body.minY - actualCover.minY, width: body.width, height: body.height)
        videoView?.applyFrame(local)
        clickCatcher?.frame = local
        root.layer?.layoutIfNeeded()
        CATransaction.commit()
        CATransaction.flush()
        win.displayIfNeeded()
    }

    func syncToTerminal(host cachedHost: HostWindowState? = nil) {
        if finishing { return }
        lastSync = ProcessInfo.processInfo.systemUptime

        if parentPID > 1 && kill(parentPID, 0) != 0 {
            finish()
            return
        }

        let terminal: HostWindowState?
        if let id = lockedWindowID {
            terminal = cachedHost ?? Self.hostWindowState(forWindowID: id)
        } else if let live = Self.frontTerminalWindow() {
            lockedWindowID = live.0
            terminal = Self.hostWindowState(forWindowID: live.0)
        } else {
            terminal = nil
        }

        if let host = terminal {
            if shouldSuspendForClose(host: host) {
                setPresented(false)
                return
            }
            lastHostFrame = host.frame
            applyGeometry(host: host.frame)
            updateMouseRouting()
            setPresented(host.isOnscreen, host: host)
            return
        }

        setPresented(false)
    }

    func setPresented(_ visible: Bool, host cachedHost: HostWindowState? = nil) {
        if visible {
            if let id = lockedWindowID, let host = cachedHost ?? Self.hostWindowState(forWindowID: id) {
                let front = NSWorkspace.shared.frontmostApplication?.processIdentifier
                let activeHost = front == host.ownerPID && Self.frontWindowID(ownerPID: host.ownerPID,
                    excluding: window?.windowNumber) == id
                if activeHost || (front == getpid() && window?.isKeyWindow == true) {
                    window?.order(.above, relativeTo: Int(id))
                } else if window?.isVisible == false { window?.orderBack(nil) }
            }
            if !isPresented {
                window?.alphaValue = 1
                isPresented = true
                startPlayback()
            }
        } else {
            if !isPresented && window?.isVisible != true { return }
            audioFadeTimer?.invalidate()
            audioFadeTimer = nil
            player?.isMuted = true
            player?.pause()
            window?.alphaValue = 0
            window?.orderOut(nil)
        }
        isPresented = visible
    }

    static func frontWindowID(ownerPID: pid_t, excluding: Int? = nil, includingPanels: Bool = false) -> CGWindowID? {
        guard let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
            as? [[String: Any]] else { return nil }
        for info in list {
            if let excluded = excluding,
               (info[kCGWindowNumber as String] as? NSNumber)?.intValue == excluded { continue }
            guard (info[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == ownerPID,
                  includingPanels || (info[kCGWindowLayer as String] as? NSNumber)?.intValue == 0,
                  (info[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1 > 0,
                  let bounds = info[kCGWindowBounds as String] as? [String: Any],
                  (bounds["Width"] as? NSNumber)?.doubleValue ?? 0 >= 80,
                  (bounds["Height"] as? NSNumber)?.doubleValue ?? 0 >= 80,
                  let number = info[kCGWindowNumber as String] as? NSNumber else { continue }
            return CGWindowID(number.uint32Value)
        }
        return nil
    }

    func updateMouseRouting() {
        guard let win = window, let host = lastHostFrame else { return }
        if isResizing || ProcessInfo.processInfo.systemUptime < settleUntil {
            win.ignoresMouseEvents = true
            return
        }
        if win.ignoresMouseEvents && NSEvent.pressedMouseButtons & 1 != 0 { return }
        win.ignoresMouseEvents = Self.isResizeEdge(NSEvent.mouseLocation, host: host)
    }

    static func isResizeEdge(_ point: NSPoint, host: NSRect) -> Bool {
        guard host.insetBy(dx: -resizeGrip, dy: -resizeGrip).contains(point) else { return false }
        return abs(point.x - host.minX) <= resizeGrip || abs(point.x - host.maxX) <= resizeGrip
            || abs(point.y - host.minY) <= resizeGrip
    }

    static func isFullscreen(_ terminal: NSRect) -> Bool {
        return NSScreen.screens.contains { screen in
            abs(screen.frame.minX - terminal.minX) < 2 && abs(screen.frame.minY - terminal.minY) < 2
                && abs(screen.frame.width - terminal.width) < 2 && abs(screen.frame.height - terminal.height) < 2
        }
    }

    static func coverFrame(from terminal: NSRect) -> NSRect {
        let topInset = isFullscreen(terminal) ? resizeGrip : titleBar
        var f = terminal
        f.size.width = max(1, f.size.width - scrollbarWidth)
        f.size.height = max(1, f.size.height - topInset)
        return f
    }

    static func isDismissKey(_ event: NSEvent) -> Bool {
        if !event.modifierFlags.intersection([.command, .control, .option]).isEmpty { return false }
        switch event.keyCode {
        case 36, 76, 53, 49, 12: return true
        default: return false
        }
    }

    static func preferredOwners() -> [String] {
        if let host = ProcessInfo.processInfo.environment["SAODEM_OVERLAY_HOST"]?.trimmingCharacters(in: .whitespaces), !host.isEmpty {
            if host.lowercased().contains("iterm") { return ["iTerm2", "iTerm"] }
            if ["terminal", "apple_terminal"].contains(host.lowercased()) { return ["Terminal"] }
            return [host]
        }
        switch ProcessInfo.processInfo.environment["TERM_PROGRAM"]?.lowercased() {
        case "apple_terminal": return ["Terminal"]
        case "iterm.app": return ["iTerm2", "iTerm"]
        case "ghostty": return ["Ghostty"]
        case "kitty": return ["kitty"]
        case "wezterm": return ["WezTerm"]
        case "warpterminal", "warp": return ["Warp"]
        case "alacritty": return ["Alacritty"]
        case "vscode": return []
        default:
            return ["iTerm2", "iTerm", "Terminal", "Ghostty", "kitty", "WezTerm", "Alacritty", "Warp"]
        }
    }

    static func frontTerminalWindow() -> (CGWindowID, NSRect)? {
        let owners = preferredOwners()
        let bundles: [String: String] = [
            "Terminal": "com.apple.Terminal", "iTerm2": "com.googlecode.iterm2", "iTerm": "com.googlecode.iterm2",
            "Ghostty": "com.mitchellh.ghostty", "kitty": "net.kovidgoyal.kitty",
            "WezTerm": "org.wezfurlong.wezterm", "Alacritty": "org.alacritty", "Warp": "dev.warp.Warp-Stable"
        ]
        let bundleIDs = Set(owners.compactMap { bundles[$0] })
        let ownerPIDs = Set(NSWorkspace.shared.runningApplications.compactMap { app -> pid_t? in
            guard let bundleID = app.bundleIdentifier, bundleIDs.contains(bundleID) else { return nil }
            return app.processIdentifier
        })
        let opts: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
        guard let list = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] else {
            return nil
        }
        for info in list {
            guard let owner = info[kCGWindowOwnerName as String] as? String,
                  let pid = info[kCGWindowOwnerPID as String] as? NSNumber,
                  ownerPIDs.contains(pid.int32Value) || owners.contains(where: {
                    owner.caseInsensitiveCompare($0) == .orderedSame
                        || owner.localizedCaseInsensitiveContains($0)
                  }),
                  let number = info[kCGWindowNumber as String] as? NSNumber,
                  let bounds = info[kCGWindowBounds as String] as? [String: Any],
                  let x = bounds["X"] as? CGFloat,
                  let y = bounds["Y"] as? CGFloat,
                  let w = bounds["Width"] as? CGFloat,
                  let h = bounds["Height"] as? CGFloat,
                  w >= 200, h >= 120,
                  (info[kCGWindowLayer as String] as? Int ?? 0) == 0 else { continue }
            return (CGWindowID(number.uint32Value), quartzToCocoa(CGRect(x: x, y: y, width: w, height: h)))
        }
        return nil
    }

    static func hostWindowState(forWindowID id: CGWindowID) -> HostWindowState? {
        let opts: CGWindowListOption = [.optionIncludingWindow, .excludeDesktopElements]
        guard let list = CGWindowListCopyWindowInfo(opts, id) as? [[String: Any]],
              let info = list.first(where: { ($0[kCGWindowNumber as String] as? NSNumber)?.uint32Value == id }),
              let owner = info[kCGWindowOwnerPID as String] as? NSNumber,
              let bounds = info[kCGWindowBounds as String] as? [String: Any],
              let x = bounds["X"] as? CGFloat,
              let y = bounds["Y"] as? CGFloat,
              let w = bounds["Width"] as? CGFloat,
              let h = bounds["Height"] as? CGFloat,
              w > 2, h > 2 else { return nil }
        return HostWindowState(
            frame: quartzToCocoa(CGRect(x: x, y: y, width: w, height: h)),
            ownerPID: pid_t(owner.int32Value),
            isOnscreen: (info[kCGWindowIsOnscreen as String] as? Bool) == true
        )
    }

    static func quartzToCocoa(_ quartz: CGRect) -> NSRect {
        let primaryH = NSScreen.screens.first(where: { $0.frame.origin == .zero })?.frame.height
            ?? NSScreen.main?.frame.height
            ?? 900
        return NSRect(
            x: quartz.origin.x,
            y: primaryH - quartz.origin.y - quartz.size.height,
            width: quartz.size.width,
            height: quartz.size.height
        )
    }

    func finish() {
        if finishing { return }
        finishing = true
        audioFadeTimer?.invalidate()
        audioFadeTimer = nil
        player?.isMuted = true
        player?.pause()
        if let win = window {
            win.alphaValue = 0
            win.orderOut(nil)
            win.setIsVisible(false)
        }
        player?.replaceCurrentItem(with: nil)
        Darwin.exit(0)
    }
}

let args = CommandLine.arguments
if args.count == 2 && args[1] == "--bounds" {
    guard let (_, frame) = App.frontTerminalWindow() else { Darwin.exit(1) }
    let primaryH = NSScreen.screens.first(where: { $0.frame.origin == .zero })?.frame.height ?? 900
    let bounds = [frame.minX, primaryH - frame.maxY, frame.maxX, primaryH - frame.minY]
    print(bounds.map { String(Double($0)) }.joined(separator: ","))
    Darwin.exit(0)
}
guard args.count >= 2 else {
    fputs("usage: PlayOverlay <mp4>", stderr)
    Darwin.exit(2)
}

let app = NSApplication.shared
let delegate = App(path: args[1])
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
