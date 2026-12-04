"""Notification-area controls on the WinForms thread used by pywebview."""


def install_tray(window, session):
    from System.Windows.Forms import (
        CloseReason, ContextMenuStrip, FormWindowState, MouseButtons,
        NotifyIcon, ToolStripMenuItem,
    )

    form = window.native
    menu = ContextMenuStrip()
    show_item = ToolStripMenuItem("Abrir DSNative")
    exit_item = ToolStripMenuItem("Sair")
    menu.Items.Add(show_item)
    menu.Items.Add(exit_item)

    icon = NotifyIcon()
    try:
        icon.Icon = form.Icon
        icon.Text = "DSNative"
        icon.ContextMenuStrip = menu

        def show(*_):
            form.Show()
            if form.WindowState == FormWindowState.Minimized:
                form.WindowState = FormWindowState.Normal
            form.Activate()

        def double_click(_sender, event):
            if event.Button == MouseButtons.Left:
                show()

        def closing(_sender, event):
            if event.CloseReason == CloseReason.UserClosing and not session._allow_close:
                event.Cancel = True
                form.Hide()
            elif not session._allow_close:
                session.disconnect()

        def closed(*_):
            icon.Visible = False
            icon.Dispose()
            menu.Dispose()

        show_item.Click += show
        exit_item.Click += lambda *_: session._request_exit()
        icon.MouseDoubleClick += double_click
        icon.Visible = True
        form.FormClosing += closing
        form.FormClosed += closed
    except Exception:
        icon.Dispose()
        menu.Dispose()
        raise

    return icon
