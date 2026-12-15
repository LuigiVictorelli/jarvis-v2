#pragma once
#include <d3d11.h>
#include <windows.ui.composition.interop.h>
#include <windows.graphics.effects.interop.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Effects.h>
#include <winrt/Windows.Graphics.DirectX.h>
#include <winrt/Windows.UI.Composition.Desktop.h>
#include <vector>
#include "scene.h"

namespace frost {
using namespace Windows::UI::Composition;
using namespace Windows::Graphics::DirectX;
namespace abiComp = ABI::Windows::UI::Composition;
namespace fx = Windows::Graphics::Effects;
namespace abiFx = ABI::Windows::Graphics::Effects;

// Expose D2D's composite effect to WinRT without pulling in Win2D.
struct Composite : implements<Composite, fx::IGraphicsEffect, fx::IGraphicsEffectSource,
                              abiFx::IGraphicsEffectD2D1Interop> {
    Windows::Foundation::IPropertyValue mode;
    std::vector<fx::IGraphicsEffectSource> sources;

    Composite(D2D1_COMPOSITE_MODE op, std::vector<fx::IGraphicsEffectSource> inputs)
        : mode(
              Windows::Foundation::PropertyValue::CreateUInt32(op).as<Windows::Foundation::IPropertyValue>()),
          sources(std::move(inputs)) {}

    hstring Name() const { return {}; }
    void Name(hstring const&) {}
    HRESULT __stdcall GetEffectId(GUID* id) noexcept override {
        *id = CLSID_D2D1Composite;
        return S_OK;
    }
    HRESULT __stdcall GetNamedPropertyMapping(LPCWSTR, UINT*,
                                              abiFx::GRAPHICS_EFFECT_PROPERTY_MAPPING*) noexcept override {
        return E_INVALIDARG;
    }
    HRESULT __stdcall GetPropertyCount(UINT* count) noexcept override {
        *count = 1;
        return S_OK;
    }
    HRESULT __stdcall GetProperty(UINT index,
                                  ABI::Windows::Foundation::IPropertyValue** value) noexcept override {
        if (index) return E_INVALIDARG;
        copy_to_abi(mode, *reinterpret_cast<void**>(value));
        return S_OK;
    }
    HRESULT __stdcall GetSourceCount(UINT* count) noexcept override {
        *count = UINT(sources.size());
        return S_OK;
    }
    HRESULT __stdcall GetSource(UINT index, abiFx::IGraphicsEffectSource** source) noexcept override {
        if (index >= sources.size()) return E_INVALIDARG;
        copy_to_abi(sources[index], *reinterpret_cast<void**>(source));
        return S_OK;
    }
};

struct Surface {
    CompositionDrawingSurface surface{nullptr};
    com_ptr<abiComp::ICompositionDrawingSurfaceInterop> interop;

    template <class Draw> void paint(float scale, Draw draw, const RECT* area = nullptr) const {
        com_ptr<ID2D1DeviceContext> dc;
        POINT offset;
        check_hresult(interop->BeginDraw(area, __uuidof(ID2D1DeviceContext), dc.put_void(), &offset));
        try {
            if (area) {
                offset.x -= area->left;
                offset.y -= area->top;
            }
            dc->SetTransform(Matrix3x2F::Scale(scale, scale) *
                             Matrix3x2F::Translation(float(offset.x), float(offset.y)));
            dc->SetTextAntialiasMode(D2D1_TEXT_ANTIALIAS_MODE_GRAYSCALE);
            dc->Clear(ColorF(0u, 0.f));
            draw(dc.get());
        } catch (...) {
            interop->EndDraw();
            throw;
        }
        check_hresult(interop->EndDraw());
    }
};

struct Canvas {
    Compositor compositor;
    Desktop::DesktopWindowTarget target{nullptr};
    CompositionGraphicsDevice graphics{nullptr};
    SpriteVisual visual{nullptr};
    Surface mask, tint, ink;
    int width = 0, height = 0;
    float scale = 0;
    int maskTop = -1;
    std::vector<unsigned> pixels;

    explicit Canvas(HWND window) {
        BOOL enable = TRUE;
        check_hresult(DwmSetWindowAttribute(window, DWMWA_USE_HOSTBACKDROPBRUSH, &enable, sizeof(enable)));
        check_hresult(compositor.as<abiComp::Desktop::ICompositorDesktopInterop>()->CreateDesktopWindowTarget(
            window, true, reinterpret_cast<abiComp::Desktop::IDesktopWindowTarget**>(put_abi(target))));
        com_ptr<ID3D11Device> d3d;
        check_hresult(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
                                        D3D11_CREATE_DEVICE_BGRA_SUPPORT, nullptr, 0, D3D11_SDK_VERSION,
                                        d3d.put(), nullptr, nullptr));
        com_ptr<ID2D1Device> d2d;
        check_hresult(D2D1CreateDevice(d3d.as<IDXGIDevice>().get(), nullptr, d2d.put()));
        check_hresult(compositor.as<abiComp::ICompositorInterop>()->CreateGraphicsDevice(
            d2d.get(), reinterpret_cast<abiComp::ICompositionGraphicsDevice**>(put_abi(graphics))));

        using Inputs = std::vector<fx::IGraphicsEffectSource>;
        using Input = CompositionEffectSourceParameter;
        auto scene =
            make<Composite>(D2D1_COMPOSITE_MODE_SOURCE_OVER,
                            Inputs{Input(L"desktop"), Input(L"tint"), Input(L"ink")});
        auto feather = make<Composite>(D2D1_COMPOSITE_MODE_SOURCE_IN,
                                       Inputs{Input(L"mask"), scene.as<fx::IGraphicsEffectSource>()});
        auto brush = compositor.CreateEffectFactory(feather).CreateBrush();
        brush.SetSourceParameter(L"desktop", compositor.CreateHostBackdropBrush());
        auto bind = [&](Surface& layer, const wchar_t* parameter) {
            layer.surface = graphics.CreateDrawingSurface({1, 1}, DirectXPixelFormat::B8G8R8A8UIntNormalized,
                                                          DirectXAlphaMode::Premultiplied);
            layer.interop = layer.surface.as<abiComp::ICompositionDrawingSurfaceInterop>();
            brush.SetSourceParameter(parameter, compositor.CreateSurfaceBrush(layer.surface));
        };
        bind(mask, L"mask");
        bind(tint, L"tint");
        bind(ink, L"ink");
        visual = compositor.CreateSpriteVisual();
        visual.Brush(brush);
        target.Root(visual);
    }

    void bitmap(ID2D1DeviceContext* dc) const {
        com_ptr<ID2D1Bitmap> b;
        auto props = BitmapProperties(PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED));
        check_hresult(dc->CreateBitmap(SizeU(width, height), pixels.data(), width * 4, props, b.put()));
        dc->DrawBitmap(b.get(), RectF(0, 0, width / scale, height / scale), 1.f,
                       D2D1_BITMAP_INTERPOLATION_MODE_NEAREST_NEIGHBOR);
    }

    void resize(float dpiScale) {
        scale = dpiScale;
        width = lroundf(Width * scale);
        height = lroundf(Height * scale);
        visual.Size({float(width), float(height)});
        for (auto layer : {&mask, &tint, &ink})
            layer->surface.Resize({width, height});
        maskTop = -1;
        pixels.resize(size_t(width) * height);
        unsigned seed = 134;
        for (auto& pixel : pixels) {
            float noise = float((seed = seed * 1664525 + 1013904223) >> 24) / 255.f - .5f;
            constexpr float opacity = .57f;
            auto channel = [&](float c) { return unsigned((c + noise * 8.f) * opacity); };
            pixel = (unsigned(opacity * 255) << 24) | (channel(29) << 16) | (channel(45) << 8) | channel(64);
        }
        tint.paint(scale, [&](auto dc) {
            bitmap(dc);
            glow(dc, WaveX + 28, WaveY, 132, 85, 0x168cf5, .18f);
            glow(dc, WaveX + 107, WaveY + 6, 198, 96, 0x845dff, .12f);
        });
    }

    void feather(int top) {
        if (top == maskTop) return;
        const float radius = std::min(64 * scale, (height - 1 - top) * .5f);
        // Distance from the nearest point on the rounded outline, in physical pixels.
        // Mirror about the first and last pixel centers, including fractional DPI.
        for (int y = 0; y < height; ++y) {
            float dy = std::max(0.f, radius - std::min(y - top, height - 1 - y));
            for (int x = 0; x < width; ++x) {
                float dx = std::max(0.f, radius - std::min(x, width - 1 - x));
                float inside = radius - sqrtf(dx * dx + dy * dy);
                pixels[y * width + x] = unsigned(255 * ramp(0, 44 * scale, inside)) << 24;
            }
        }
        mask.paint(scale, [&](auto dc) { bitmap(dc); });
        maskTop = top;
    }

    void draw(Scene& scene, double now, bool full = false) {
        bool changed = scene.advance(now);
        feather(lroundf(scene.top(now) * scale));
        RECT strip{lroundf((WaveX - 32) * scale), lroundf((WaveY - 30) * scale),
                   lroundf((WaveX + 96) * scale), lroundf((WaveY + 30) * scale)};
        ink.paint(scale, [&](auto dc) {
            scene.drawWave(dc, now);
            scene.drawText(dc, now);
        }, full || changed ? nullptr : &strip);
    }
};
} // namespace frost
