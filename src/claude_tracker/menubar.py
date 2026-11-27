"""The app: one process, one menu bar icon, one dashboard window (opened from the icon)."""
from __future__ import annotations

from .server import start
from .stats import compute


def _fmt(n: float) -> str:
    for u, d in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if n >= d:
            return f"{n / d:.1f}{u}"
    return str(int(n))


def run() -> None:
    import objc
    from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered,
                        NSMenu, NSMenuItem, NSStatusBar, NSVariableStatusItemLength, NSWindow,
                        NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
                        NSWindowStyleMaskResizable, NSWindowStyleMaskTitled)
    from Foundation import NSMakeRect, NSObject, NSTimer, NSURL, NSURLRequest
    from WebKit import WKWebView, WKWebViewConfiguration

    _, url = start()

    class Delegate(NSObject):
        def applicationDidFinishLaunching_(self, _):
            self.window = None
            self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
            self.menu = NSMenu.alloc().init()
            self.item.setMenu_(self.menu)
            self.refresh_(None)
            NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                30, self, b"refresh:", None, True)

        def refresh_(self, _):
            d = compute(30)
            t, td, lim = d["totals"], d["today"], d.get("limits") or {}
            fh, sd = lim.get("five_hour"), lim.get("seven_day")
            title = "✻ " + (f"{fh['pct']:.0f}%" if fh else _fmt(td["all"]))
            self.item.button().setTitle_(title)
            lines = []
            if fh:
                lines.append(f"Session: {fh['pct']:.0f}% used · resets {fh['resets']}")
            if sd:
                lines.append(f"Weekly: {sd['pct']:.0f}% used · resets {sd['resets']}")
            if not lim:
                lines.append("Plan limits: run  claude-tracker --install-statusline")
            lines += [f"Today: {_fmt(td['all'])} tokens · ${td['cost']:.2f}",
                      f"Last 30 days: {_fmt(t['all'])} tokens · ${t['cost']:.2f}"]
            self.menu.removeAllItems()
            for line in lines:
                it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(line, None, "")
                it.setEnabled_(False)
                self.menu.addItem_(it)
            self.menu.addItem_(NSMenuItem.separatorItem())
            for name, sel, key in (("Open Dashboard…", b"openDash:", "d"),
                                   ("Quit Claude Tracker", b"quit:", "q")):
                it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(name, sel, key)
                it.setTarget_(self)
                self.menu.addItem_(it)

        def openDash_(self, _):
            if self.window is None:  # created once, then only shown/hidden: never a second window
                mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                        | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable)
                w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                    NSMakeRect(0, 0, 1080, 820), mask, NSBackingStoreBuffered, False)
                w.setTitle_("Claude Tracker")
                w.setReleasedWhenClosed_(False)
                w.setFrameAutosaveName_("ClaudeTrackerWindow")
                w.center()
                web = WKWebView.alloc().initWithFrame_configuration_(
                    w.contentView().bounds(), WKWebViewConfiguration.alloc().init())
                web.setAutoresizingMask_(18)  # width + height sizable
                web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url)))
                w.setContentView_(web)
                self.window, self.web = w, web
            else:
                self.web.reload_(None)
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            self.window.makeKeyAndOrderFront_(None)

        def quit_(self, _):
            NSApplication.sharedApplication().terminate_(None)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)  # menu bar only, no Dock icon
    # minimal main menu so Cmd+W / Cmd+Q / Cmd+C work in the window
    main, appitem = NSMenu.alloc().init(), NSMenuItem.alloc().init()
    main.addItem_(appitem)
    sub = NSMenu.alloc().init()
    sub.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Close Window", b"performClose:", "w"))
    sub.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Copy", b"copy:", "c"))
    appitem.setSubmenu_(sub)
    app.setMainMenu_(main)
    delegate = Delegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()
