using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

public sealed class Foreground : IDisposable {
    const uint EVENT_SYSTEM_FOREGROUND = 3;
    const uint EVENT_OBJECT_FOCUS = 0x8005;
    delegate void Callback(IntPtr hook, uint ev, IntPtr hwnd, int obj, int child, uint thread, uint tick);
    [DllImport("user32.dll", SetLastError=true)]
    static extern IntPtr SetWinEventHook(uint min, uint max, IntPtr dll, Callback cb, uint pid, uint tid, uint flags);
    [DllImport("user32.dll")] static extern bool UnhookWinEvent(IntPtr hook);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);

    readonly Thread thread;
    readonly ManualResetEvent ready = new ManualResetEvent(false);
    readonly Callback callback;
    volatile bool stopping;
    Exception failure;
    int count;
    readonly bool trackFocus;
    int focusCount;
    public int Count { get { return Volatile.Read(ref count); } }
    public int FocusCount { get { return Volatile.Read(ref focusCount); } }

    public static string Describe(IntPtr hwnd) {
        int pid;
        GetWindowThreadProcessId(hwnd, out pid);
        string name;
        try { name = Process.GetProcessById(pid).ProcessName; }
        catch { name = "?"; }
        return String.Format("hwnd={0} pid={1} exe={2}", hwnd, pid, name);
    }

    public static void Log(string message) {
        Console.WriteLine("{0:O} tick={1} {2}", DateTimeOffset.Now, unchecked((uint)Environment.TickCount), message);
    }

    public Foreground() : this(false) {}

    public Foreground(bool trackFocus) {
        this.trackFocus = trackFocus;
        callback = OnEvent;
        thread = new Thread(Record) { IsBackground = true };
        thread.Start();
        ready.WaitOne();
        if (failure != null) throw failure;
    }

    void OnEvent(IntPtr hook, uint ev, IntPtr hwnd, int obj, int child, uint tid, uint tick) {
        if (ev == EVENT_OBJECT_FOCUS) {
            Interlocked.Increment(ref focusCount);
            Log("EVENT_OBJECT_FOCUS eventTick=" + tick + " " + Describe(hwnd) + " object=" + obj + " child=" + child);
            return;
        }
        Interlocked.Increment(ref count);
        Log("EVENT_SYSTEM_FOREGROUND eventTick=" + tick + " " + Describe(hwnd));
    }

    void Record() {
        var hook = SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, IntPtr.Zero, callback, 0, 0, 0);
        if (hook == IntPtr.Zero) {
            failure = new Win32Exception();
            ready.Set();
            return;
        }
        var focus = IntPtr.Zero;
        if (trackFocus) {
            focus = SetWinEventHook(EVENT_OBJECT_FOCUS, EVENT_OBJECT_FOCUS, IntPtr.Zero, callback, 0, 0, 0);
            if (focus == IntPtr.Zero) {
                failure = new Win32Exception();
                UnhookWinEvent(hook);
                ready.Set();
                return;
            }
        }
        Log("hook installed global out-of-context " + Describe(GetForegroundWindow()) + (trackFocus ? " focus=armed" : ""));
        ready.Set();
        while (!stopping) {
            Application.DoEvents();
            Thread.Sleep(5);
        }
        Application.DoEvents();
        if (trackFocus && !UnhookWinEvent(focus)) failure = new Win32Exception();
        if (!UnhookWinEvent(hook)) failure = new Exception("UnhookWinEvent failed");
        Log("hook stopped events=" + Count + " " + Describe(GetForegroundWindow()) + (trackFocus ? " focus=" + FocusCount : ""));
    }

    public void Dispose() {
        stopping = true;
        thread.Join();
        ready.Dispose();
        if (failure != null) throw failure;
    }
}
