import AppKit
import WebKit
import ServiceManagement

let productID = "io.github.a523959108-rgb.liuxiang"
let serviceURL = URL(string: "http://127.0.0.1:18797")!
let repositoryURL = URL(string: "https://github.com/a523959108-rgb/liuxiang")!
let accent = NSColor(name: "LiuxiangAccent") { appearance in
    appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        ? NSColor(srgbRed: 0.43, green: 0.61, blue: 1.0, alpha: 1)
        : NSColor(srgbRed: 0.16, green: 0.37, blue: 0.84, alpha: 1)
}
let uploadTint = NSColor(name: "LiuxiangUpload") { appearance in
    appearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        ? NSColor(srgbRed: 0.89, green: 0.64, blue: 0.37, alpha: 1)
        : NSColor(srgbRed: 0.76, green: 0.45, blue: 0.15, alpha: 1)
}

func byteString(_ value: Double) -> String {
    var n = max(0, value), i = 0
    let units = ["B", "KB", "MB", "GB", "TB"]
    while n >= 1024 && i < units.count - 1 { n /= 1024; i += 1 }
    return String(format: i == 0 ? "%.0f %@" : n >= 100 ? "%.1f %@" : "%.2f %@", n, units[i])
}
func label(_ text: String, size: CGFloat = 12, weight: NSFont.Weight = .regular, color: NSColor = .labelColor) -> NSTextField {
    let view = NSTextField(labelWithString: text)
    view.font = .systemFont(ofSize: size, weight: weight)
    view.textColor = color
    view.lineBreakMode = .byTruncatingMiddle
    view.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
    return view
}
/// Label with tabular digits so live values don't jitter between refreshes.
func numeric(_ text: String, size: CGFloat, weight: NSFont.Weight = .regular, color: NSColor = .labelColor) -> NSTextField {
    let view = label(text, size: size, weight: weight, color: color)
    view.font = .monospacedDigitSystemFont(ofSize: size, weight: weight)
    view.lineBreakMode = .byTruncatingTail
    return view
}
func caption(_ text: String) -> NSTextField { label(text, size: 11, color: .secondaryLabelColor) }
func stack(_ views: [NSView], vertical: Bool = false, spacing: CGFloat = 8) -> NSStackView {
    let result = NSStackView(views: views)
    result.orientation = vertical ? .vertical : .horizontal
    result.alignment = vertical ? .leading : .centerY
    result.spacing = spacing
    return result
}
func spacer() -> NSView { let v = NSView(); v.setContentHuggingPriority(.defaultLow, for: .horizontal); return v }
func separator() -> NSBox { let b = NSBox(); b.boxType = .separator; return b }
func symbol(_ name: String, size: CGFloat, weight: NSFont.Weight = .semibold, tint: NSColor) -> NSImageView {
    let view = NSImageView(image: NSImage(systemSymbolName: name, accessibilityDescription: nil) ?? NSImage())
    view.symbolConfiguration = .init(pointSize: size, weight: weight)
    view.contentTintColor = tint
    view.setContentHuggingPriority(.required, for: .horizontal)
    view.setContentCompressionResistancePriority(.required, for: .horizontal)
    return view
}

/// Small filled circle used for the collector state.
final class StatusDot: NSView {
    var color: NSColor = .tertiaryLabelColor { didSet { needsDisplay = true } }
    override var intrinsicContentSize: NSSize { NSSize(width: 7, height: 7) }
    override func draw(_ dirtyRect: NSRect) { color.setFill(); NSBezierPath(ovalIn: bounds).fill() }
    override func viewDidChangeEffectiveAppearance() { needsDisplay = true }
}

/// Thin share bar: quiet track with an accent fill proportional to `fraction`.
final class MeterBar: NSView {
    var fraction: CGFloat = 0 { didSet { needsDisplay = true } }
    override var intrinsicContentSize: NSSize { NSSize(width: NSView.noIntrinsicMetric, height: 3) }
    override func draw(_ dirtyRect: NSRect) {
        let radius = bounds.height / 2
        NSColor.quaternaryLabelColor.setFill()
        NSBezierPath(roundedRect: bounds, xRadius: radius, yRadius: radius).fill()
        let f = max(0, min(1, fraction))
        guard f > 0 else { return }
        var fill = bounds
        fill.size.width = max(bounds.height, bounds.width * f)
        accent.setFill()
        NSBezierPath(roundedRect: fill, xRadius: radius, yRadius: radius).fill()
    }
    override func viewDidChangeEffectiveAppearance() { needsDisplay = true }
}

/// One "top app" line: rank, name (truncates), value, and a share bar under the name.
final class TopRow: NSView {
    let number: NSTextField
    let name = label("等待流量记录", size: 12.5)
    let value = numeric("—", size: 12, weight: .medium, color: .secondaryLabelColor)
    let bar = MeterBar()
    init(index: Int) {
        number = numeric("\(index + 1)", size: 11, weight: .medium, color: .tertiaryLabelColor)
        super.init(frame: .zero)
        for view in [number, name, value, bar] as [NSView] { view.translatesAutoresizingMaskIntoConstraints = false; addSubview(view) }
        value.setContentCompressionResistancePriority(.required, for: .horizontal)
        value.setContentHuggingPriority(.required, for: .horizontal)
        NSLayoutConstraint.activate([
            number.leadingAnchor.constraint(equalTo: leadingAnchor),
            number.widthAnchor.constraint(equalToConstant: 14),
            number.firstBaselineAnchor.constraint(equalTo: name.firstBaselineAnchor),
            name.leadingAnchor.constraint(equalTo: number.trailingAnchor, constant: 6),
            name.topAnchor.constraint(equalTo: topAnchor),
            name.trailingAnchor.constraint(lessThanOrEqualTo: value.leadingAnchor, constant: -12),
            value.trailingAnchor.constraint(equalTo: trailingAnchor),
            value.firstBaselineAnchor.constraint(equalTo: name.firstBaselineAnchor),
            bar.leadingAnchor.constraint(equalTo: name.leadingAnchor),
            bar.trailingAnchor.constraint(equalTo: trailingAnchor),
            bar.topAnchor.constraint(equalTo: name.bottomAnchor, constant: 5),
            bar.heightAnchor.constraint(equalToConstant: 3),
            bar.bottomAnchor.constraint(equalTo: bottomAnchor)
        ])
    }
    required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }
}

final class SummaryController: NSViewController {
    static let width: CGFloat = 372
    weak var owner: AppDelegate?
    let dot = StatusDot()
    let status = label("正在启动", size: 11, color: .secondaryLabelColor)
    let total = numeric("—", size: 28, weight: .semibold)
    let down = numeric("—", size: 13, weight: .medium)
    let up = numeric("—", size: 13, weight: .medium)
    let count = numeric("—", size: 13, weight: .medium)
    let downSpeed = numeric("—", size: 15, weight: .medium)
    let upSpeed = numeric("—", size: 15, weight: .medium)
    let rate = label("等待首次采样", size: 11, color: .secondaryLabelColor)
    let detail = label("仅本机存储 · 保留 90 天", size: 10, color: .tertiaryLabelColor)
    var topNames: [NSTextField] = []
    var topValues: [NSTextField] = []
    var topBars: [MeterBar] = []
    let pause = NSButton(title: "暂停采集", target: nil, action: nil)

    override func loadView() {
        let root = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: Self.width, height: 420))
        root.material = .popover; root.blendingMode = .withinWindow
        view = root

        // Header: mark, name, collector state.
        let mark = symbol("arrow.up.arrow.down", size: 12, tint: accent)
        let title = label("流向", size: 13, weight: .semibold)
        title.setContentCompressionResistancePriority(.required, for: .horizontal)
        status.setContentCompressionResistancePriority(.required, for: .horizontal)
        status.lineBreakMode = .byClipping
        dot.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([dot.widthAnchor.constraint(equalToConstant: 7), dot.heightAnchor.constraint(equalToConstant: 7)])
        let heading = stack([mark, title, spacer(), dot, status], spacing: 6)

        // Today's attributed proxy total and its split.
        let hero = stack([caption("今日代理流量 · 已归因"), total], vertical: true, spacing: 1)
        func metric(_ title: String, _ value: NSTextField) -> NSStackView { stack([caption(title), value], vertical: true, spacing: 3) }
        let metrics = stack([metric("下载", down), metric("上传", up), metric("活跃代理连接", count)], spacing: 12)
        metrics.distribution = .fillEqually; metrics.alignment = .top

        // Live speed sampled from active proxy connections.
        let speeds = stack([
            stack([symbol("arrow.down", size: 11, tint: accent), downSpeed], spacing: 5),
            stack([symbol("arrow.up", size: 11, tint: uploadTint), upSpeed], spacing: 5)
        ], spacing: 12)
        speeds.distribution = .fillEqually
        rate.lineBreakMode = .byTruncatingTail

        // Top apps today.
        let appsHead = stack([caption("今日应用 Top 3"), spacer(), label("占今日代理用量", size: 10, color: .tertiaryLabelColor)])
        var rows: [TopRow] = []
        for index in 0..<3 {
            let row = TopRow(index: index)
            topNames.append(row.name); topValues.append(row.value); topBars.append(row.bar)
            rows.append(row)
        }
        let appRows = stack(rows, vertical: true, spacing: 10)

        // Actions: secondary controls on the left, primary on the right.
        let open = NSButton(title: "打开完整面板", target: owner, action: #selector(AppDelegate.openDashboard))
        open.bezelStyle = .rounded; open.keyEquivalent = "\r"
        pause.target = owner; pause.action = #selector(AppDelegate.togglePause); pause.bezelStyle = .rounded
        let options = NSButton(image: NSImage(systemSymbolName: "gearshape", accessibilityDescription: "设置与更多")!, target: owner, action: #selector(AppDelegate.optionsClicked(_:)))
        options.bezelStyle = .rounded; options.toolTip = "设置与更多"
        let footer = stack([pause, options, spacer(), open], spacing: 8)

        let separators = (0..<3).map { _ in separator() }
        let speedTitle = caption("代理实时速率")
        let content = stack([heading, separators[0], hero, metrics, speedTitle, speeds, rate, separators[1], appsHead, appRows, separators[2], footer, detail], vertical: true, spacing: 12)
        content.setCustomSpacing(14, after: metrics)
        content.setCustomSpacing(6, after: speedTitle)
        content.setCustomSpacing(4, after: speeds)
        content.setCustomSpacing(10, after: appsHead)
        content.setCustomSpacing(8, after: footer)
        content.translatesAutoresizingMaskIntoConstraints = false
        root.addSubview(content)
        NSLayoutConstraint.activate([
            root.widthAnchor.constraint(equalToConstant: Self.width),
            content.topAnchor.constraint(equalTo: root.topAnchor, constant: 14),
            content.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 16),
            content.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -16),
            content.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -12)
        ])
        let fullWidth: [NSView] = [heading, metrics, speeds, rate, appsHead, appRows, footer, detail, separators[0], separators[1], separators[2]]
        for row in fullWidth {
            row.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true
        }
        for row in rows { row.widthAnchor.constraint(equalTo: appRows.widthAnchor).isActive = true }
        root.layoutSubtreeIfNeeded()
        preferredContentSize = NSSize(width: Self.width, height: ceil(root.fittingSize.height))
    }

    func update(_ data: [String: Any]) {
        let live = data["live"] as? [String: Any] ?? [:]
        let mode = live["status"] as? String ?? "connecting"
        let online = mode == "connected", paused = mode == "paused"
        status.stringValue = online ? "正在采集" : paused ? "已暂停" : "等待代理"
        status.textColor = .secondaryLabelColor
        dot.color = online ? .systemGreen : paused ? .tertiaryLabelColor : .systemOrange
        let selected = data["selected"] as? [String: Double] ?? [:]
        let upload = selected["upload"] ?? 0, download = selected["download"] ?? 0
        total.stringValue = byteString(upload + download)
        down.stringValue = byteString(download); up.stringValue = byteString(upload)
        let active = (live["active"] as? [[String: Any]] ?? []).filter { ($0["route"] as? String) == "proxy" }
        count.stringValue = String(active.count)
        let downRate = active.reduce(0.0) { $0 + ($1["downloadRate"] as? Double ?? 0) }
        let upRate = active.reduce(0.0) { $0 + ($1["uploadRate"] as? Double ?? 0) }
        downSpeed.stringValue = online ? "\(byteString(downRate))/s" : "—"
        upSpeed.stringValue = online ? "\(byteString(upRate))/s" : "—"
        rate.stringValue = online ? "按活跃代理连接采样，不含直连" : paused ? "暂停期间的流量不会补计" : "Clash 恢复后自动继续采集"
        rate.toolTip = nil
        pause.title = paused ? "恢复采集" : "暂停采集"
        pause.isEnabled = true
        let rows = data["rows"] as? [[String: Any]] ?? []
        let sum = upload + download
        for index in 0..<3 {
            if index < rows.count {
                let row = rows[index]
                let value = (row["upload"] as? Double ?? 0) + (row["download"] as? Double ?? 0)
                topNames[index].stringValue = row["name"] as? String ?? "未识别应用"
                topNames[index].textColor = .labelColor
                topNames[index].toolTip = topNames[index].stringValue
                topValues[index].stringValue = byteString(value)
                topBars[index].fraction = sum > 0 ? CGFloat(value / sum) : 0
            } else {
                topNames[index].stringValue = "暂无记录"; topNames[index].textColor = .tertiaryLabelColor; topNames[index].toolTip = nil
                topValues[index].stringValue = "—"; topBars[index].fraction = 0
            }
        }
        detail.stringValue = "已归因代理用量 · 日本时间 · 仅本机存储"
        owner?.isPaused = paused
        owner?.setStatusRate(downRate, paused: paused)
    }

    func showError(_ text: String) {
        status.stringValue = "未连接"; status.textColor = .secondaryLabelColor
        dot.color = .systemOrange
        downSpeed.stringValue = "—"; upSpeed.stringValue = "—"
        rate.stringValue = text; rate.toolTip = text
        pause.isEnabled = false
        owner?.setStatusRate(0, paused: false)
    }
}

final class DashboardController: NSObject, WKNavigationDelegate, WKDownloadDelegate {
    let window: NSWindow
    let webView: WKWebView
    override init() {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        webView = WKWebView(frame: .zero, configuration: config)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1250, height: 840), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        super.init()
        window.title = "流向 · 代理流量账本"
        window.minSize = NSSize(width: 760, height: 560)
        window.tabbingMode = .disallowed
        window.backgroundColor = .windowBackgroundColor
        webView.underPageBackgroundColor = .windowBackgroundColor
        window.contentView = webView
        window.isReleasedWhenClosed = false
        window.setFrameAutosaveName("FlowMeterDashboard")
        window.center()
        webView.navigationDelegate = self
        webView.load(URLRequest(url: serviceURL))
    }
    func show() { window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true) }
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { decisionHandler(.cancel); return }
        if url.host == "127.0.0.1" && url.port == 18797 {
            decisionHandler(url.path == "/api/export" ? .download : .allow)
        } else if url.absoluteString == "about:blank" { decisionHandler(.allow) }
        else { decisionHandler(.cancel) }
    }
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "liuxiang-traffic.csv"
        panel.title = "导出流量记录"
        panel.beginSheetModal(for: window) { result in completionHandler(result == .OK ? panel.url : nil) }
    }
    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        guard (error as NSError).code != NSURLErrorCancelled else { return }
        let alert = NSAlert(); alert.messageText = "导出未完成"; alert.informativeText = error.localizedDescription
        alert.beginSheetModal(for: window)
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var statusItem: NSStatusItem!
    let popover = NSPopover()
    var summary: SummaryController!
    var dashboard: DashboardController?
    var backend: Process?
    var timer: Timer?
    var busy = false
    var starting = false
    var stopping = false
    var terminating = false
    var isPaused = false
    var wantsPaused = false
    var failureCount = 0
    var backendLog: FileHandle?
    let controlToken = UUID().uuidString + UUID().uuidString
    let dataURL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/FlowMeter", isDirectory: true)
    let session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = [:]
        config.timeoutIntervalForRequest = 3
        return URLSession(configuration: config)
    }()

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem.autosaveName = "FlowMeterStatusItem"
        if let button = statusItem.button {
            button.image = NSImage(systemSymbolName: "arrow.up.arrow.down", accessibilityDescription: "流向 · 代理流量")
            button.image?.isTemplate = true
            button.imagePosition = .imageLeading
            button.target = self; button.action = #selector(togglePopover)
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
            button.toolTip = "流向 · 点击查看代理流量"
        }
        summary = SummaryController(); summary.owner = self
        _ = summary.view
        popover.contentViewController = summary
        popover.contentSize = summary.preferredContentSize
        popover.behavior = .transient
        configureMainMenu()
        startBackend()
        timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in self?.refresh() }
        if CommandLine.arguments.contains("--show-dashboard") {
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.openDashboard() }
        }
        if CommandLine.arguments.contains("--show-summary") {
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.togglePopover() }
        }
    }
    func configureMainMenu() {
        let menu = NSMenu(), app = NSMenuItem(), edit = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "显示菜单栏概览", action: #selector(showSummary), keyEquivalent: "1").target = self
        appMenu.addItem(withTitle: "打开完整面板", action: #selector(openDashboard), keyEquivalent: "2").target = self
        appMenu.addItem(withTitle: "关闭面板", action: #selector(closeDashboard), keyEquivalent: "w").target = self
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "退出流向", action: #selector(quit), keyEquivalent: "q").target = self
        app.submenu = appMenu; menu.addItem(app)
        let editMenu = NSMenu(title: "编辑")
        for (name, action, key) in [("复制", "copy:", "c"), ("粘贴", "paste:", "v"), ("剪切", "cut:", "x"), ("全选", "selectAll:", "a")] {
            editMenu.addItem(withTitle: name, action: Selector(action), keyEquivalent: key)
        }
        edit.submenu = editMenu; menu.addItem(edit); NSApp.mainMenu = menu
    }
    @objc func togglePopover() {
        if NSApp.currentEvent?.type == .rightMouseUp { showOptions(statusItem.button!); return }
        guard let button = statusItem.button else { return }
        if popover.isShown { popover.performClose(nil) }
        else { showSummary() }
    }
    @objc func showSummary() {
        guard !popover.isShown, let button = statusItem.button else { return }
        refresh(); popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
        NSApp.activate(ignoringOtherApps: true)
    }
    @objc func closeDashboard() { dashboard?.window.close() }
    func setStatusRate(_ rate: Double, paused: Bool) {
        let show = UserDefaults.standard.bool(forKey: "showSpeed")
        statusItem.button?.title = paused ? " Ⅱ" : show ? " ↓" + byteString(rate) + "/s" : ""
        statusItem.button?.font = .monospacedDigitSystemFont(ofSize: 10, weight: .regular)
    }
    @objc func openDashboard() {
        popover.performClose(nil)
        if dashboard == nil { dashboard = DashboardController() }
        dashboard?.show()
        if dashboard?.webView.url == nil { dashboard?.webView.load(URLRequest(url: serviceURL)) }
    }
    @objc func optionsClicked(_ sender: NSButton) { showOptions(sender) }
    func showOptions(_ sender: NSView) {
        let menu = NSMenu()
        func item(_ title: String, _ action: Selector) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: ""); i.target = self; menu.addItem(i); return i
        }
        let login = item("登录时自动启动", #selector(toggleLogin))
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        if SMAppService.mainApp.status == .requiresApproval { login.title = "登录启动：前往系统设置批准…" }
        item("菜单栏显示下载速率", #selector(toggleSpeed)).state = UserDefaults.standard.bool(forKey: "showSpeed") ? .on : .off
        menu.addItem(.separator())
        _ = item("在浏览器打开面板", #selector(openBrowser))
        _ = item("打开数据文件夹", #selector(openData))
        _ = item("重新连接采集器", #selector(retryBackend))
        _ = item("GitHub 项目", #selector(openRepository))
        _ = item("关于流向", #selector(about))
        menu.addItem(.separator())
        _ = item("退出流向并停止采集", #selector(quit))
        menu.popUp(positioning: nil, at: NSPoint(x: 0, y: sender.bounds.height), in: sender)
    }
    @objc func toggleLogin() {
        do {
            if SMAppService.mainApp.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems(); return }
            if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() }
            else { try SMAppService.mainApp.register() }
            if SMAppService.mainApp.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
        } catch { alert("无法更新登录启动", "请先把流向拖入“应用程序”后再试。\n\(error.localizedDescription)") }
    }
    @objc func toggleSpeed() { UserDefaults.standard.set(!UserDefaults.standard.bool(forKey: "showSpeed"), forKey: "showSpeed"); refresh() }
    @objc func openBrowser() { NSWorkspace.shared.open(serviceURL) }
    @objc func openData() { NSWorkspace.shared.open(dataURL) }
    @objc func openRepository() { NSWorkspace.shared.open(repositoryURL) }
    @objc func about() {
        alert("流向 1.0.0", "看清代理流量都去了哪里。\n\nmacOS 菜单栏应用 · 数据仅保存在本机\nMIT License · © 2026 a523959108-rgb\n\n只统计采集运行期间的流量；未归因流量在完整面板中单列。当前安装包为本地签名，尚未经过 Apple 公证。")
    }
    func alert(_ title: String, _ message: String) { let a = NSAlert(); a.messageText = title; a.informativeText = message; NSApp.activate(ignoringOtherApps: true); a.runModal() }

    func startBackend() {
        guard !starting && !stopping && !terminating && backend?.isRunning != true else { return }
        starting = true
        session.dataTask(with: serviceURL.appendingPathComponent("api/health")) { [weak self] data, _, _ in
            DispatchQueue.main.async {
                guard let self = self, !self.terminating else { return }
                if let data = data, let health = try? JSONSerialization.jsonObject(with: data) as? [String: Any], health["app"] as? String == "proxy-meter" {
                    self.starting = false
                    self.summary.showError("已有采集器占用端口，请先退出旧版本")
                    return
                }
                self.launchBackendProcess()
            }
        }.resume()
    }
    func launchBackendProcess() {
        defer { starting = false }
        guard let resources = Bundle.main.resourceURL else { return }
        do {
            try FileManager.default.createDirectory(at: dataURL, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            let log = dataURL.appendingPathComponent("collector.log")
            if let attrs = try? FileManager.default.attributesOfItem(atPath: log.path), let size = attrs[.size] as? Int, size > 2_000_000 {
                let old = dataURL.appendingPathComponent("collector.previous.log")
                try? FileManager.default.removeItem(at: old); try? FileManager.default.moveItem(at: log, to: old)
            }
            if !FileManager.default.fileExists(atPath: log.path) { FileManager.default.createFile(atPath: log.path, contents: nil, attributes: [.posixPermissions: 0o600]) }
            backendLog = try FileHandle(forWritingTo: log); try backendLog?.seekToEnd()
            let process = Process()
            process.executableURL = resources.appendingPathComponent("backend/flowmeter-core")
            process.arguments = ["--data-dir", dataURL.path, "--parent-pid", String(ProcessInfo.processInfo.processIdentifier)]
            var environment = ProcessInfo.processInfo.environment
            environment["FLOWMETER_INSTANCE"] = productID
            environment["FLOWMETER_CONTROL_TOKEN"] = controlToken
            environment["PYTHONUNBUFFERED"] = "1"
            process.environment = environment
            process.standardOutput = backendLog; process.standardError = backendLog; process.standardInput = FileHandle.nullDevice
            process.terminationHandler = { [weak self] exited in DispatchQueue.main.async {
                guard let self = self else { return }
                guard self.backend === exited else { return }
                self.backend = nil; self.backendLog = nil
                if self.terminating { NSApp.reply(toApplicationShouldTerminate: true); return }
                if !self.stopping {
                    self.failureCount += 1
                    self.summary.showError("采集器退出，正在尝试恢复")
                    if self.failureCount <= 3 { DispatchQueue.main.asyncAfter(deadline: .now() + 3) { self.startBackend() } }
                }
            } }
            try process.run(); backend = process
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.refresh() }
        } catch { summary.showError("启动失败：\(error.localizedDescription)") }
    }
    @objc func retryBackend() {
        guard !terminating && !stopping && !starting else { return }
        failureCount = 0
        if let process = backend, process.isRunning {
            stopping = true; process.terminate()
            DispatchQueue.global().async {
                process.waitUntilExit()
                DispatchQueue.main.async {
                    if self.backend === process { self.backend = nil; self.backendLog = nil }
                    self.stopping = false; self.startBackend()
                }
            }
        } else { startBackend() }
    }
    func refresh() {
        guard !busy && !terminating else { return }
        busy = true
        session.dataTask(with: URL(string: serviceURL.absoluteString + "/api/stats?scope=proxy&group=app&period=today")!) { [weak self] data, response, _ in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.busy = false
                guard let data = data, (response as? HTTPURLResponse)?.statusCode == 200, let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    self.summary.showError("未连接采集器 · 可从设置中重新连接"); return
                }
                self.summary.update(object)
            }
        }.resume()
    }
    @objc func togglePause() {
        guard backend?.isRunning == true else { summary.showError("请先退出旧采集器，再重新连接"); return }
        summary.pause.isEnabled = false
        wantsPaused = !isPaused
        var request = URLRequest(url: serviceURL.appendingPathComponent(wantsPaused ? "api/pause" : "api/resume"))
        request.httpMethod = "POST"; request.setValue(controlToken, forHTTPHeaderField: "X-FlowMeter-Control")
        session.dataTask(with: request) { [weak self] _, response, _ in
            DispatchQueue.main.async {
                guard let self = self else { return }
                if (response as? HTTPURLResponse)?.statusCode != 200 { self.summary.showError("操作失败，请重新连接采集器") }
                else { self.refresh() }
            }
        }.resume()
    }
    @objc func quit() { NSApp.terminate(nil) }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        timer?.invalidate(); terminating = true
        if let process = backend, process.isRunning {
            process.terminate()
            DispatchQueue.main.asyncAfter(deadline: .now() + 8) { NSApp.reply(toApplicationShouldTerminate: true) }
            return .terminateLater
        }
        return .terminateNow
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !flag { showSummary() }
        return true
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
