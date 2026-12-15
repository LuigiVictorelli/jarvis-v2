#define NOMINMAX
#include <windows.h>
#include <dwmapi.h>
#include <DispatcherQueue.h>
#include <winrt/Windows.System.h>
#include <chrono>
#include <memory>
#include <utility>
#include "composition.h"

extern "C" IMAGE_DOS_HEADER __ImageBase;

namespace frost {
constexpr wchar_t ClassName[] = L"Jarvis.Frost";
const auto Instance = reinterpret_cast<HINSTANCE>(&__ImageBase);
constexpr UINT_PTR FrameTimer = 1;

struct Runtime {
    Windows::System::DispatcherQueueController queue{nullptr};

    Runtime() { init_apartment(apartment_type::single_threaded); }

    void prepare() {
        if (!Windows::System::DispatcherQueue::GetForCurrentThread())
            check_hresult(CreateDispatcherQueueController(
                {sizeof(DispatcherQueueOptions), DQTYPE_THREAD_CURRENT, DQTAT_COM_NONE},
                reinterpret_cast<PDISPATCHERQUEUECONTROLLER*>(put_abi(queue))));
    }

    ~Runtime() noexcept {
        if (queue) {
            try {
                // Our current-thread queue needs message dispatch to finish shutting down.
                auto shutdown = queue.ShutdownQueueAsync();
                bool quitting = false;
                int code = 0;
                while (shutdown.Status() == Windows::Foundation::AsyncStatus::Started) {
                    MSG msg{};
                    if (!PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
                        MsgWaitForMultipleObjectsEx(0, nullptr, 20, QS_ALLINPUT, MWMO_INPUTAVAILABLE);
                    } else if (msg.message == WM_QUIT) {
                        quitting = true;
                        code = int(msg.wParam);
                    } else {
                        TranslateMessage(&msg);
                        DispatchMessageW(&msg);
                    }
                }
                if (quitting) PostQuitMessage(code);
            } catch (...) {
                OutputDebugStringW(L"Jarvis Frost dispatcher shutdown failed");
            }
            queue = nullptr;
        }
        uninit_apartment();
    }
};

struct Overlay;
Overlay* active = nullptr;
LRESULT CALLBACK procedure(HWND, UINT, WPARAM, LPARAM) noexcept;
LRESULT CALLBACK wheel(int, WPARAM, LPARAM) noexcept;

struct Overlay {
    Runtime runtime;
    Scene scene;
    std::unique_ptr<Canvas> canvas;
    DWORD thread = GetCurrentThreadId();
    ATOM windowClass = 0;
    HWND window = nullptr;
    HHOOK hook = nullptr;
    POINT origin{};
    HRESULT failure = S_OK;
    using Clock = std::chrono::steady_clock;
    Clock::time_point start = Clock::now();

    double now() const { return std::chrono::duration<double>(Clock::now() - start).count(); }

    void open(const RECT& work, UINT dpi) {
        runtime.prepare();
        WNDCLASSW wc{};
        wc.hInstance = Instance;
        wc.lpszClassName = ClassName;
        wc.lpfnWndProc = procedure;
        windowClass = RegisterClassW(&wc);
        check_bool(windowClass);
        window = CreateWindowExW(WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOREDIRECTIONBITMAP |
                                     WS_EX_NOACTIVATE | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
                                 ClassName, L"Jarvis Frost", WS_POPUP | WS_DISABLED, 0, 0, 1, 1, nullptr,
                                 nullptr, Instance, nullptr);
        check_pointer(window);
        check_bool(SetLayeredWindowAttributes(window, 0, 255, LWA_ALPHA));
        canvas = std::make_unique<Canvas>(window);
        place(work, dpi);
        check_bool(SetTimer(window, FrameTimer, 32, nullptr));
    }

    void place(const RECT& work, UINT dpi) {
        float scale = dpi / 96.f;
        if (scale != canvas->scale) {
            canvas->resize(scale);
            canvas->draw(scene, now(), true);
        }
        POINT next{work.right - canvas->width, work.bottom - canvas->height};
        check_bool(SetWindowPos(window, HWND_TOPMOST, next.x, next.y, canvas->width, canvas->height,
                                SWP_NOACTIVATE | SWP_SHOWWINDOW));
        origin = next;
    }

    void unhook() noexcept {
        if (hook) UnhookWindowsHookEx(std::exchange(hook, nullptr));
    }

    HRESULT stop(HRESULT error) noexcept {
        failure = error;
        unhook();
        KillTimer(window, FrameTimer);
        return error;
    }

    void update(Phase phase, const wchar_t* label, const wchar_t* reply) {
        double time = now();
        scene.update(phase, label, reply, time);
        if (scene.reply.travel() <= 0)
            unhook();
        else if (!hook) {
            hook = SetWindowsHookExW(WH_MOUSE_LL, wheel, Instance, 0);
            check_pointer(hook);
        }
        canvas->draw(scene, time);
    }

    ~Overlay() {
        unhook();
        if (window) KillTimer(window, FrameTimer);
        canvas.reset();
        if (window) DestroyWindow(window);
        if (windowClass) UnregisterClassW(ClassName, Instance);
    }
};

LRESULT CALLBACK wheel(int code, WPARAM message, LPARAM lp) noexcept {
    if (code == HC_ACTION && message == WM_MOUSEWHEEL && active && active->hook) {
        const auto& event = *reinterpret_cast<MSLLHOOKSTRUCT*>(lp);
        float scale = active->canvas->scale;
        float x = (event.pt.x - active->origin.x) / scale;
        float y = (event.pt.y - active->origin.y) / scale;
        int modifiers = GetAsyncKeyState(VK_CONTROL) | GetAsyncKeyState(VK_SHIFT) |
                        GetAsyncKeyState(VK_MENU) | GetAsyncKeyState(VK_LWIN) | GetAsyncKeyState(VK_RWIN);
        if (!(modifiers & 0x8000) && active->scene.wheel(x, y, GET_WHEEL_DELTA_WPARAM(event.mouseData)))
            return 1;
    }
    return CallNextHookEx(nullptr, code, message, lp);
}

LRESULT CALLBACK procedure(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) noexcept {
    switch (msg) {
    case WM_NCHITTEST:
        return HTTRANSPARENT;
    case WM_MOUSEACTIVATE:
        return MA_NOACTIVATE;
    case WM_CLOSE:
        return 0;
    case WM_TIMER:
        if (wp == FrameTimer && active && active->window == hwnd) {
            try {
                active->canvas->draw(active->scene, active->now());
            } catch (...) {
                active->stop(to_hresult());
            }
            return 0;
        }
    }
    return DefWindowProcW(hwnd, msg, wp, lp);
}

bool valid(const RECT* work, UINT dpi) {
    return work && work->right > work->left && work->bottom > work->top && dpi > 0 &&
           Width * (dpi / 96.f) <= D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION;
}

HRESULT ready() {
    if (!active) return E_HANDLE;
    if (active->thread != GetCurrentThreadId()) return RPC_E_WRONG_THREAD;
    return active->failure;
}
} // namespace frost

extern "C" __declspec(dllexport) HRESULT WINAPI FrostOpen(const RECT* work, UINT dpi, HWND* out) noexcept {
    using namespace frost;
    if (!out) return E_POINTER;
    *out = nullptr;
    if (!valid(work, dpi)) return E_INVALIDARG;
    if (active) return HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS);
    try {
        auto overlay = std::make_unique<Overlay>();
        overlay->open(*work, dpi);
        active = overlay.release();
        *out = active->window;
        return S_OK;
    } catch (...) {
        return to_hresult();
    }
}

extern "C" __declspec(dllexport) HRESULT WINAPI FrostPlace(const RECT* work, UINT dpi) noexcept {
    using namespace frost;
    if (!valid(work, dpi)) return E_INVALIDARG;
    if (auto hr = ready(); FAILED(hr)) return hr;
    try {
        active->place(*work, dpi);
        return S_OK;
    } catch (...) {
        return active->stop(to_hresult());
    }
}

extern "C" __declspec(dllexport) HRESULT WINAPI
    FrostUpdate(int phase, const wchar_t* label, const wchar_t* reply) noexcept {
    using namespace frost;
    if (phase < Listening || phase > Other || !label) return E_INVALIDARG;
    if (auto hr = ready(); FAILED(hr)) return hr;
    try {
        active->update(static_cast<Phase>(phase), label, reply);
        return S_OK;
    } catch (...) {
        return active->stop(to_hresult());
    }
}

extern "C" __declspec(dllexport) void WINAPI FrostClose() noexcept {
    using namespace frost;
    if (active && active->thread == GetCurrentThreadId()) delete std::exchange(active, nullptr);
}
