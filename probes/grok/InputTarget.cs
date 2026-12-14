using System;
using System.ComponentModel;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

public sealed class InputTarget : IDisposable {
    [DllImport("user32.dll", SetLastError=true)]
    static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] static extern void mouse_event(uint flags, int dx, int dy, uint data, UIntPtr extra);

    readonly ManualResetEvent ready = new ManualResetEvent(false);
    readonly Thread thread;
    Exception failure;
    Form form;
    public IntPtr Handle { get; private set; }

    public InputTarget(string state) {
        thread = new Thread(() => Run(state)) { IsBackground = true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        ready.WaitOne();
        if (failure != null) throw failure;
    }

    void Run(string state) {
        try {
            if (SetThreadDpiAwarenessContext(new IntPtr(-4)) == IntPtr.Zero)
                throw new Win32Exception();
            var screen = state == "secondary"
                ? Screen.AllScreens.Single(s => !s.Primary) : Screen.PrimaryScreen;
            var area = screen.WorkingArea;
            if (state == "partial") {
                area.X += area.Width / 2;
                area.Width -= area.Width / 2;
            }
            using (form = new Form {
                Text = "Jarvis input test", FormBorderStyle = FormBorderStyle.None,
                StartPosition = FormStartPosition.Manual, Bounds = area,
                BackColor = Color.FromArgb(36, 45, 56)
            }) {
                form.Shown += (s, e) => {
                    Handle = form.Handle;
                    form.Activate();
                    if (Foreground.GetForegroundWindow() != Handle) FocusTestWindow();
                    ready.Set();
                };
                form.MouseDown += (s, e) => Mouse("down", e);
                form.MouseUp += (s, e) => Mouse("up", e);
                form.KeyDown += (s, e) => Key("keydown", e.KeyCode);
                form.KeyUp += (s, e) => Key("keyup", e.KeyCode);
                Application.Run(form);
            }
        } catch (Exception error) {
            failure = error;
            ready.Set();
        }
    }

    void FocusTestWindow() {
        var original = Cursor.Position;
        var point = form.PointToScreen(new Point(80, 80));
        form.TopMost = true;
        try {
            Cursor.Position = point;
            if (Cursor.Position == point && WindowFromPoint(point) == Handle)
                mouse_event(0x02 | 0x04, 0, 0, 0, UIntPtr.Zero);
        } finally {
            Cursor.Position = original;
            form.TopMost = false;
        }
    }

    void Key(string action, Keys key) {
        Record(action + " " + (key == Keys.F23 || key == Keys.F24 ? key.ToString() : "unexpected"));
    }

    void Mouse(string action, MouseEventArgs e) {
        var point = form.PointToScreen(e.Location);
        Record(action + " " + e.Button + " " + point.X + " " + point.Y);
    }

    void Record(string input) {
        Foreground.Log("received " + input + " " + Foreground.Describe(Handle));
    }

    public void Dispose() {
        if (thread.IsAlive) form.BeginInvoke(new Action(form.Close));
        thread.Join();
        ready.Dispose();
        if (failure != null) throw failure;
    }
}
