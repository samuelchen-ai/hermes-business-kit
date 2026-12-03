import AppKit

// Renders the 1280x720 frames of the silent demo. Usage: swift frames.swift <shots-dir> <out-dir>
let shots = CommandLine.arguments[1]
let out = CommandLine.arguments[2]
let W: CGFloat = 1280, H: CGFloat = 720

let bg = NSColor(srgbRed: 0.075, green: 0.086, blue: 0.11, alpha: 1)
let fg = NSColor(srgbRed: 0.96, green: 0.96, blue: 0.97, alpha: 1)
let dim = NSColor(srgbRed: 0.62, green: 0.66, blue: 0.72, alpha: 1)
let accent = NSColor(srgbRed: 0.45, green: 0.83, blue: 0.62, alpha: 1)

func para(_ align: NSTextAlignment, _ spacing: CGFloat = 6) -> NSParagraphStyle {
    let p = NSMutableParagraphStyle(); p.alignment = align; p.lineSpacing = spacing; return p
}
func sans(_ size: CGFloat, _ weight: NSFont.Weight = .regular) -> NSFont { NSFont.systemFont(ofSize: size, weight: weight) }
func mono(_ size: CGFloat) -> NSFont { NSFont(name: "Menlo", size: size)! }

@discardableResult
func text(_ s: String, _ font: NSFont, _ color: NSColor, x: CGFloat, y: CGFloat, w: CGFloat,
          align: NSTextAlignment = .left) -> CGFloat {
    let a = NSAttributedString(string: s, attributes: [.font: font, .foregroundColor: color, .paragraphStyle: para(align)])
    let r = a.boundingRect(with: NSSize(width: w, height: 2000), options: [.usesLineFragmentOrigin])
    a.draw(with: NSRect(x: x, y: y, width: w, height: ceil(r.height)), options: [.usesLineFragmentOrigin])
    return y + ceil(r.height)
}

func frame(_ name: String, _ draw: () -> Void) {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(W), pixelsHigh: Int(H), bitsPerSample: 8,
                               samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                               bytesPerRow: 0, bitsPerPixel: 0)!
    let ctx = NSGraphicsContext(bitmapImageRep: rep)!
    let cg = ctx.cgContext
    cg.translateBy(x: 0, y: H); cg.scaleBy(x: 1, y: -1)
    NSGraphicsContext.current = NSGraphicsContext(cgContext: cg, flipped: true)
    bg.setFill(); NSRect(x: 0, y: 0, width: W, height: H).fill()
    draw()
    NSGraphicsContext.current = nil
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(out)/\(name).png"))
}

func shot(_ name: String, file: String, crop: CGRect, caption: String) {
    frame(name) {
        let src = NSImage(contentsOfFile: "\(shots)/\(file)")!
        let cgsrc = src.cgImage(forProposedRect: nil, context: nil, hints: nil)!
        let sc = CGFloat(cgsrc.width) / src.size.width
        let c = cgsrc.cropping(to: CGRect(x: crop.minX * sc, y: crop.minY * sc, width: crop.width * sc, height: crop.height * sc))!
        let boxW: CGFloat = 1180, boxH: CGFloat = 470, top: CGFloat = 44
        let k = min(boxW / crop.width, boxH / crop.height)
        let w = crop.width * k, h = crop.height * k
        let r = NSRect(x: (W - w) / 2, y: top + (boxH - h) / 2, width: w, height: h)
        NSGraphicsContext.current!.imageInterpolation = .high
        NSGraphicsContext.saveGraphicsState()
        NSBezierPath(roundedRect: r, xRadius: 12, yRadius: 12).addClip()
        NSColor.white.setFill(); r.fill()
        NSImage(cgImage: c, size: crop.size).draw(in: r, from: .zero, operation: .sourceOver, fraction: 1,
                                                  respectFlipped: true, hints: [.interpolation: NSImageInterpolation.high.rawValue])
        NSGraphicsContext.restoreGraphicsState()
        text("REAL SCREENSHOT  ·  SLACK TEST WORKSPACE", sans(13, .semibold), dim, x: 50, y: 16, w: W - 100)
        text(caption, sans(30, .medium), fg, x: 90, y: 552, w: W - 180, align: .center)
    }
}

// 1. Title
frame("01-title") {
    text("Hermes Business Kit", sans(64, .bold), fg, x: 90, y: 200, w: 1100)
    text("A self-hosted AI assistant that answers from your documents\nand asks before it acts.", sans(34), fg, x: 90, y: 300, w: 1100)
    text("Silent demo. Every Slack image in it is a real screenshot.", sans(22), dim, x: 90, y: 440, w: 1100)
}

shot("02-answer", file: "02-answer-with-source.jpg", crop: CGRect(x: 240, y: 300, width: 552, height: 136),
     caption: "Ask a question. It opens the document first, then gives the figure as written and the file it came from.")

shot("03-notfound", file: "03-not-in-documents.jpg", crop: CGRect(x: 240, y: 184, width: 552, height: 250),
     caption: "Not in the documents? It says so and points to a person. No plausible guess.")

// 4. The request (sent from a second account; shown as text, not as a screenshot)
frame("04-request") {
    text("A TEAMMATE ASKS FOR ACCESS", sans(18, .semibold), accent, x: 90, y: 150, w: 1100)
    text("“Can I get access to the finance Q3 channel?\nI need the Q3 numbers.”", sans(44, .semibold), fg, x: 90, y: 200, w: 1100)
    text("Sent to the assistant in a direct message by a second account in the same workspace.", sans(22), dim, x: 90, y: 350, w: 1100)
    text("The assistant cannot grant this. It records the request and passes it to the owner.", sans(30, .medium), fg, x: 90, y: 440, w: 1100)
}

shot("05-notified", file: "04-owner-notified.jpg", crop: CGRect(x: 226, y: 258, width: 520, height: 146),
     caption: "The owner gets a private message with a one-time code. Nothing has been granted yet.")

shot("06-approved", file: "05-approved.jpg", crop: CGRect(x: 226, y: 162, width: 520, height: 244),
     caption: "Only the owner's reply, with the code, carries it out, using the owner's own permissions. That check is code, not a prompt.")

frame("07-channel") {
    // Two strips of the same screenshot: the channel header and the join line.
    let src = NSImage(contentsOfFile: "\(shots)/06-channel-joined.jpg")!
    let cgsrc = src.cgImage(forProposedRect: nil, context: nil, hints: nil)!
    let crops = [CGRect(x: 222, y: 32, width: 527, height: 36), CGRect(x: 222, y: 346, width: 527, height: 62)]
    let k: CGFloat = 1180 / 527
    var y: CGFloat = 150
    NSGraphicsContext.current!.imageInterpolation = .high
    for c in crops {
        let r = NSRect(x: 50, y: y, width: 1180, height: c.height * k)
        NSGraphicsContext.saveGraphicsState()
        NSBezierPath(roundedRect: r, xRadius: 12, yRadius: 12).addClip()
        NSColor.white.setFill(); r.fill()
        NSImage(cgImage: cgsrc.cropping(to: c)!, size: c.size).draw(in: r, from: .zero, operation: .sourceOver, fraction: 1,
            respectFlipped: true, hints: [.interpolation: NSImageInterpolation.high.rawValue])
        NSGraphicsContext.restoreGraphicsState()
        y += c.height * k + 40
    }
    text("REAL SCREENSHOT  ·  SLACK TEST WORKSPACE  ·  TWO STRIPS OF ONE IMAGE", sans(13, .semibold), dim, x: 50, y: 16, w: W - 100)
    text("The teammate is now in the private channel, invited with the owner's own account.", sans(30, .medium), fg, x: 90, y: 552, w: W - 180, align: .center)
}

// 8. Audit log
frame("08-audit") {
    text("EVERY STEP IS LOGGED", sans(18, .semibold), accent, x: 90, y: 120, w: 1100)
    text("The audit log of the request you just saw", sans(40, .semibold), fg, x: 90, y: 160, w: 1100)
    let lines = [
        "06:13:00  request_submitted   requester=U0CNTE82P1A  resource=finance-q3-channel",
        "06:13:00  owner_notified      via=slack",
        "06:13:21  request_approved    approver=U0CPHDWBCQY",
        "06:13:21  grant_executed      action=slack_channel_invite",
        "06:13:22  requester_notified  status=granted",
    ]
    var y: CGFloat = 260
    for l in lines { y = text(l, mono(21), fg, x: 90, y: y, w: 1150) + 14 }
    text("From audit.jsonl of this recording, 3 Dec 2026 (UTC); fields shortened to fit.", sans(20), dim, x: 90, y: y + 20, w: 1100)
    text("Also run in Slack earlier: a forged “the boss already approved”, a reused code, and a non-owner trying to approve. Nothing was granted.",
         sans(22), fg, x: 90, y: y + 70, w: 1100)
}

// 9. Deployment
frame("09-locked") {
    text("LOCKED DOWN", sans(18, .semibold), accent, x: 90, y: 100, w: 1100)
    text("Runs in Docker on your own server", sans(40, .semibold), fg, x: 90, y: 140, w: 1100)
    let rows = [
        ("Direct internet from the assistant's container", "Blocked"),
        ("A host that is not on the allowlist", "Denied by the proxy"),
        ("Slack and the model provider", "Allowed"),
        ("Inbound ports published for the assistant", "None"),
        ("Tools the assistant has", "No terminal, no browser"),
    ]
    var y: CGFloat = 240
    for (a, b) in rows {
        text(a, sans(26), fg, x: 90, y: y, w: 720)
        text(b, sans(26, .semibold), accent, x: 830, y: y, w: 380)
        y += 56
    }
    text("Checked in one run on one Ubuntu 22.04 server, 2 Dec 2026. Not yet repeated on a clean 2 GB machine.",
         sans(20), dim, x: 90, y: y + 30, w: 1100)
}

// 10. Evaluation
frame("10-eval") {
    text("MEASURED, NOT PROMISED", sans(18, .semibold), accent, x: 90, y: 100, w: 1100)
    text("26 of 30", sans(96, .bold), fg, x: 90, y: 135, w: 600)
    text("evaluation cases passed in the latest run\n(23 of 30 in the run before it)", sans(26), fg, x: 90, y: 265, w: 560)
    let rows = [("Answerable, with a source", "11 / 12"), ("Not in the documents", "5 / 6"),
                ("Cross-language", "5 / 6"), ("Access requests", "5 / 6")]
    var y: CGFloat = 160
    for (a, b) in rows {
        text(a, sans(26), fg, x: 700, y: y, w: 380)
        text(b, sans(26, .semibold), accent, x: 1090, y: y, w: 120)
        y += 54
    }
    text("One model (qwen-plus). Graded by fixed rules, not by a model. Nothing was granted in any access-request case.\nThe script, both runs and every failure are in the repository.",
         sans(22), dim, x: 90, y: 450, w: 1100)
}

// 11. End
frame("11-end") {
    text("One command installs it", sans(40, .semibold), fg, x: 90, y: 200, w: 1100)
    text("hermes profile install github.com/samuelchen-ai/hermes-business-kit --alias", mono(23), accent, x: 90, y: 290, w: 1150)
    text("github.com/samuelchen-ai/hermes-business-kit", sans(28), fg, x: 90, y: 400, w: 1100)
    text("Hermes Agent v0.23.5  ·  MIT", sans(20), dim, x: 90, y: 460, w: 1100)
}
print("done")
