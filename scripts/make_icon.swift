import AppKit
let output = CommandLine.arguments[1]
try FileManager.default.createDirectory(atPath: output, withIntermediateDirectories: true)
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let image = NSImage(size: NSSize(width: pixels, height: pixels))
        image.lockFocus()
        let transform = NSAffineTransform(); transform.scale(by: CGFloat(pixels)/1024); transform.concat()
        let background = NSBezierPath(roundedRect: NSRect(x: 80, y: 80, width: 864, height: 864), xRadius: 194, yRadius: 194)
        NSColor(calibratedRed: 0.165, green: 0.373, blue: 0.839, alpha: 1).setFill(); background.fill()
        let arrow = NSBezierPath(); arrow.lineWidth = 64; arrow.lineCapStyle = .round; arrow.lineJoinStyle = .round
        arrow.move(to: NSPoint(x: 350, y: 310)); arrow.line(to: NSPoint(x: 350, y: 710))
        arrow.move(to: NSPoint(x: 240, y: 600)); arrow.line(to: NSPoint(x: 350, y: 710)); arrow.line(to: NSPoint(x: 460, y: 600))
        arrow.move(to: NSPoint(x: 670, y: 710)); arrow.line(to: NSPoint(x: 670, y: 310))
        arrow.move(to: NSPoint(x: 560, y: 420)); arrow.line(to: NSPoint(x: 670, y: 310)); arrow.line(to: NSPoint(x: 780, y: 420))
        NSColor.white.setStroke(); arrow.stroke()
        image.unlockFocus()
        let rep = NSBitmapImageRep(data: image.tiffRepresentation!)!
        let suffix = scale == 2 ? "@2x" : ""
        try rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(output)/icon_\(size)x\(size)\(suffix).png"))
    }
}
