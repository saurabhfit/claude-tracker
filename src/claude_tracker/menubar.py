"""The app: one process, one menu bar icon. Click it for a popover; "Open Dashboard" opens the one window."""
from __future__ import annotations

import json
import sys

from .server import start
from .stats import compute


def _fmt(n: float) -> str:
    for u, d in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if n >= d:
            return f"{n / d:.1f}{u}"
    return str(int(n))


def run(self_test: str | None = None) -> None:
    import objc
    from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered,
                        NSBitmapImageFileTypePNG, NSBitmapImageRep, NSMenu, NSMenuItem, NSPopover,
                        NSStatusBar, NSVariableStatusItemLength, NSViewController, NSWindow,
                        NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
                        NSWindowStyleMaskResizable, NSWindowStyleMaskTitled)
    from Foundation import NSMakeRect, NSMakeSize, NSObject, NSTimer, NSURL, NSURLRequest
    from WebKit import WKUserContentController, WKWebView, WKWebViewConfiguration

    _, base = start()
    POP_W = 380
    state = {}

    def make_web(frame, path):
        cfg = WKWebViewConfiguration.alloc().init()
        ucc = WKUserContentController.alloc().init()
        ucc.addScriptMessageHandler_name_(bridge, "native")  # page -> app: window.webkit.messageHandlers.native
        cfg.setUserContentController_(ucc)
        web = WKWebView.alloc().initWithFrame_configuration_(frame, cfg)
        web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(base + path)))
        return web

    class Bridge(NSObject, protocols=[objc.protocolNamed("WKScriptMessageHandler")]):
        def userContentController_didReceiveScriptMessage_(self, ucc, msg):
            body = str(msg.body())
            d = state["delegate"]
            if body == "openDashboard":
                d.pop.performClose_(None)
                d.openDash_(None)
            elif body == "quit":
                NSApplication.sharedApplication().terminate_(None)
            elif body.startswith("h:"):  # popover reports its content height
                try:
                    d.pop.setContentSize_(NSMakeSize(POP_W, max(300, min(860, int(body[2:])))))
                except ValueError:
                    pass

    bridge = Bridge.alloc().init()

    class Delegate(NSObject):
        def applicationDidFinishLaunching_(self, _):
            self.window = self.web = None
            self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
            btn = self.item.button()
            btn.setTarget_(self)
            btn.setAction_(b"togglePopover:")
            self.pop = NSPopover.alloc().init()
            self.pop.setBehavior_(1)  # transient: closes when you click elsewhere
            self.pop.setContentSize_(NSMakeSize(POP_W, 560))
            vc = NSViewController.alloc().init()
            self.popweb = make_web(NSMakeRect(0, 0, POP_W, 560), "popover")
            vc.setView_(self.popweb)
            self.pop.setContentViewController_(vc)
            self.refresh_(None)
            NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                30, self, b"refresh:", None, True)
            NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                6, self, b"refresh:", None, False)  # pick up live numbers soon after launch
            if self_test:
                self.openDash_(None)
                self.togglePopover_(None)
                NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                    4.0, self, b"selfTestPrep:", None, False)

        def togglePopover_(self, _):
            if self.pop.isShown():
                self.pop.performClose_(None)
                return
            btn = self.item.button()
            self.popweb.evaluateJavaScript_completionHandler_("window.refresh && window.refresh()", None)
            self.pop.showRelativeToRect_ofView_preferredEdge_(btn.bounds(), btn, 1)  # 1 = below the icon
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

        def selfTestPrep_(self, _):
            self.popweb.evaluateJavaScript_completionHandler_("window.refresh && window.refresh()", None)
            self.web.evaluateJavaScript_completionHandler_("load()", None)
            NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                2.5, self, b"selfTest:", None, False)

        def selfTest_(self, _):
            res = {"menubar_title": str(self.item.button().title()), "window_visible": bool(self.window.isVisible()),
                   "popover_shown": bool(self.pop.isShown())}

            def snap(web, path, then):
                def done(image, error):
                    if image is not None:
                        rep = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                        rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {}).writeToFile_atomically_(
                            path, True)
                    res[path.rsplit("-", 1)[-1]] = path if image is not None else str(error)
                    then()
                web.takeSnapshotWithConfiguration_completionHandler_(None, done)

            def finish():
                print(json.dumps(res))
                sys.stdout.flush()
                NSApplication.sharedApplication().terminate_(None)

            snap(self.web, self_test + "-dashboard.png",
                 lambda: snap(self.popweb, self_test + "-popover.png", finish))

        def refresh_(self, _):
            try:
                d = compute("24h")
                fh = (d.get("limits") or {}).get("five_hour")
                stale = bool((d.get("limits") or {}).get("stale"))
                title = f"{fh['pct']:.0f}%{'?' if stale else ''}" if fh else _fmt(d["totals"]["all"])
                self.item.button().setTitle_("✻ " + title)
            except Exception as e:  # never let a bad log line kill the menu bar app
                self.item.button().setTitle_("✻ !")
                print("refresh failed:", e, file=sys.stderr)

        def openDash_(self, _):
            if self.window is None:  # created once, then only shown: never a second window
                mask = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                        | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable)
                w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                    NSMakeRect(0, 0, 1180, 860), mask, NSBackingStoreBuffered, False)
                w.setTitle_("Claude Tracker")
                w.setReleasedWhenClosed_(False)
                w.setFrameAutosaveName_("ClaudeTrackerWindow")
                w.center()
                web = make_web(w.contentView().bounds(), "")
                web.setAutoresizingMask_(18)  # width + height sizable
                w.setContentView_(web)
                self.window, self.web = w, web
            else:
                self.web.reload_(None)
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            self.window.makeKeyAndOrderFront_(None)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)  # menu bar only, no Dock icon
    main, appitem = NSMenu.alloc().init(), NSMenuItem.alloc().init()  # Cmd+W / Cmd+C / Cmd+Q in the window
    main.addItem_(appitem)
    sub = NSMenu.alloc().init()
    for title, sel, key in (("Close Window", b"performClose:", "w"), ("Copy", b"copy:", "c"),
                            ("Quit Claude Tracker", b"terminate:", "q")):
        sub.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key))
    appitem.setSubmenu_(sub)
    app.setMainMenu_(main)
    delegate = Delegate.alloc().init()
    state["delegate"] = delegate
    app.setDelegate_(delegate)
    app.run()
