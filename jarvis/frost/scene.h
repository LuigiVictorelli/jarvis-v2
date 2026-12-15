#pragma once
#include <d2d1_1.h>
#include <dwrite.h>
#include <winrt/base.h>
#include <algorithm>
#include <cmath>
#include <string>
#include <string_view>

namespace frost {
using namespace D2D1;
using namespace winrt;

constexpr float MaxReplyHeight = 208; // DIPs
constexpr float Width = 456, Height = MaxReplyHeight + 206;
constexpr float Left = 56, Right = Width - 50, Baseline = Height - 88;
constexpr float Line = 26, WaveX = Left - 2, WaveY = Height - 52;
constexpr float Pi = 3.14159265f;
enum Phase { Listening, Heard, Sending, Waiting, Playing, Other };

inline float ramp(float a, float b, float x) {
    float t = std::clamp((x - a) / (b - a), 0.f, 1.f);
    return t * t * (3 - 2 * t);
}

inline auto stops(ID2D1RenderTarget* dc, std::initializer_list<D2D1_GRADIENT_STOP> colors) {
    com_ptr<ID2D1GradientStopCollection> s;
    check_hresult(dc->CreateGradientStopCollection(colors.begin(), UINT32(colors.size()), s.put()));
    return s;
}
inline void glow(ID2D1RenderTarget* dc, float x, float y, float w, float h, unsigned rgb, float a) {
    auto colors = stops(dc, {{0, ColorF(rgb, a)}, {1, ColorF(rgb, 0.f)}});
    auto ellipse = Ellipse(Point2F(x, y), w, h);
    com_ptr<ID2D1RadialGradientBrush> brush;
    check_hresult(dc->CreateRadialGradientBrush(RadialGradientBrushProperties(ellipse.point, Point2F(), w, h),
                                                colors.get(), brush.put()));
    dc->FillEllipse(ellipse, brush.get());
}

struct Reply {
    com_ptr<IDWriteTextLayout> layout;
    float height = 0;
    float visible() const { return std::min(MaxReplyHeight, height); }
    float travel() const { return height - visible(); }
    float marginTop() const { return layout ? Baseline - visible() - 52 : Height - 104; }
};

struct Scene {
    com_ptr<IDWriteFactory> factory;
    com_ptr<IDWriteTextFormat> statusFont, bodyFont;
    com_ptr<IDWriteTextLayout> label;
    std::wstring labelText;
    float labelScale = 1;
    Phase phase = Other;
    Reply reply;
    float scroll = 0, requested = 0;
    float previousTop = reply.marginTop();
    double statusStart = 0, replyStart = -1, lastFrame = 0;

    Scene() {
        check_hresult(DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED, __uuidof(IDWriteFactory),
                                          reinterpret_cast<IUnknown**>(factory.put())));
        auto font = [&](float size, DWRITE_FONT_WEIGHT weight) {
            com_ptr<IDWriteTextFormat> f;
            check_hresult(factory->CreateTextFormat(L"Segoe UI Variable Text", nullptr, weight,
                                                    DWRITE_FONT_STYLE_NORMAL, DWRITE_FONT_STRETCH_NORMAL,
                                                    size, L"en-US", f.put()));
            return f;
        };
        statusFont = font(15.5f, DWRITE_FONT_WEIGHT_SEMI_BOLD);
        check_hresult(statusFont->SetWordWrapping(DWRITE_WORD_WRAPPING_NO_WRAP));
        bodyFont = font(18.5f, DWRITE_FONT_WEIGHT_NORMAL);
        check_hresult(bodyFont->SetLineSpacing(DWRITE_LINE_SPACING_METHOD_UNIFORM, Line, 20));
    }

    com_ptr<IDWriteTextLayout> layout(std::wstring_view text, IDWriteTextFormat* font, float width,
                                      DWRITE_TEXT_METRICS& metrics) const {
        com_ptr<IDWriteTextLayout> result;
        check_hresult(
            factory->CreateTextLayout(text.data(), UINT32(text.size()), font, width, FLT_MAX, result.put()));
        check_hresult(result->GetMetrics(&metrics));
        return result;
    }

    float arrival(double now) const { return ramp(0, .48f, float(now - replyStart)); }
    float top(double now) const { return std::lerp(previousTop, reply.marginTop(), arrival(now)); }

    void update(Phase next, const wchar_t* status, const wchar_t* body, double now) {
        DWRITE_TEXT_METRICS metrics{};
        if (phase != next || labelText != status) {
            constexpr float room = Right - (Left + 78);
            label = layout(status, statusFont.get(), room, metrics);
            labelScale = room / std::max(room, metrics.widthIncludingTrailingWhitespace);
            labelText = status;
            phase = next;
            statusStart = now;
        }
        if (body) {
            Reply replacement;
            if (*body) {
                replacement.layout = layout(body, bodyFont.get(), Right - Left, metrics);
                replacement.height = metrics.height;
            }
            previousTop = top(now);
            reply = std::move(replacement);
            replyStart = now;
            requested = scroll = 0;
        }
    }

    bool wheel(float x, float y, int delta) noexcept {
        float visibleTop = std::max(Baseline - reply.visible(), top(lastFrame));
        if (reply.travel() <= 0 || x < Left - 6 || x >= Right + 22 || y < visibleTop || y >= Baseline)
            return false;
        requested = std::clamp(requested - delta * Line * 3 / WHEEL_DELTA, 0.f, reply.travel());
        return true;
    }

    bool advance(double now) {
        bool moving = scroll != requested || arrival(lastFrame) < 1 || lastFrame - statusStart < .28;
        scroll += (requested - scroll) * (1 - std::exp(-float(now - lastFrame) * 15));
        if (std::abs(requested - scroll) < .05f) scroll = requested;
        lastFrame = now;
        return moving;
    }

    void drawText(ID2D1RenderTarget* dc, double now) const {
        constexpr unsigned foreground = 0xf9fbff, ink = 0xe3efff;
        com_ptr<ID2D1SolidColorBrush> pen;
        float enter = ramp(0, .28f, float(now - statusStart));
        check_hresult(dc->CreateSolidColorBrush(ColorF(ink, enter), pen.put()));
        if (label) {
            auto origin = Point2F(Left + 78, WaveY - 10.8f * labelScale + 6 * (1 - enter));
            Matrix3x2F transform;
            dc->GetTransform(&transform);
            dc->SetTransform(Matrix3x2F::Scale(labelScale, labelScale, origin) * transform);
            dc->DrawTextLayout(origin, label.get(), pen.get(), D2D1_DRAW_TEXT_OPTIONS_NO_SNAP);
            dc->SetTransform(transform);
        }
        if (!reply.layout) return;
        float opacity = arrival(now);
        float top = Baseline - reply.visible();
        float in = opacity * (1 - ramp(0, 18, scroll)),
              out = opacity * (1 - ramp(0, 18, reply.travel() - scroll));
        auto colors = stops(dc, {{0, ColorF(foreground, in)},
                                 {.119f, ColorF(foreground, opacity)},
                                 {.875f, ColorF(foreground, opacity)},
                                 {1, ColorF(foreground, out)}});
        com_ptr<ID2D1LinearGradientBrush> shade;
        check_hresult(dc->CreateLinearGradientBrush(
            LinearGradientBrushProperties(Point2F(0, top), Point2F(0, Baseline)), colors.get(), shade.put()));
        dc->PushAxisAlignedClip(RectF(Left - 5, top, Right + 5, Baseline), D2D1_ANTIALIAS_MODE_ALIASED);
        dc->DrawTextLayout(Point2F(Left, top - scroll + 12 * (1 - opacity)), reply.layout.get(), shade.get(),
                           D2D1_DRAW_TEXT_OPTIONS_NO_SNAP);
        dc->PopAxisAlignedClip();

        if (reply.travel() > 0) {
            float size = reply.visible() * reply.visible() / reply.height;
            float pos = top + scroll / reply.travel() * (reply.visible() - size);
            pen->SetColor(ColorF(ink, .13f * opacity));
            dc->FillRoundedRectangle(RoundedRect(RectF(Right + 15, top, Right + 17, Baseline), 1, 1),
                                     pen.get());
            pen->SetColor(ColorF(ink, .72f * opacity));
            dc->FillRoundedRectangle(RoundedRect(RectF(Right + 15, pos, Right + 17, pos + size), 1, 1),
                                     pen.get());
        }
    }

    void drawWave(ID2D1RenderTarget* dc, double now) const {
        float t = float(std::fmod(now, 3600.0)), age = float(now - statusStart);
        float a = ramp(0, .48f, age);
        float strength = .85f + .15f * sinf(2.8f * t);
        float x = WaveX, y = WaveY;
        constexpr int span = 64;
        auto blue = 0x77baff;
        auto aqua = 0x60ffe8;
        auto lilac = 0xd8a8ff;
        auto ribbon = stops(dc, {{0, ColorF(aqua, 0.f)},
                                 {.15f, ColorF(aqua)},
                                 {.47f, ColorF(blue)},
                                 {.80f, ColorF(lilac)},
                                 {1, ColorF(lilac, 0.f)}});
        com_ptr<ID2D1LinearGradientBrush> line;
        check_hresult(dc->CreateLinearGradientBrush(
            LinearGradientBrushProperties(Point2F(x, y), Point2F(x + span, y)), ribbon.get(), line.put()));
        float pulse = phase == Sending ? fmodf(age * 1.04f, 1.f) : .5f + .18f * sinf(t * 2.4f);
        float energy = phase == Heard ? 1.18f : phase == Waiting ? .38f : phase == Playing ? 1.05f : .9f;
        glow(dc, x + span * pulse, y, 29, 20, 0x2da5ff,
             .42f * strength * (phase == Sending ? sinf(Pi * pulse) : 1));
        float amplitudes[span];
        for (int k = 1; k <= span; ++k) {
            float u = float(k) / span, dist = u - pulse;
            amplitudes[k - 1] =
                9.8f * sinf(u * Pi) * (.3f + energy * a * (.53f + .69f * expf(-dist * dist * 23)));
        }
        for (int j = 0; j <= 16; ++j) {
            float v = j / 16.f;
            bool edge = j == 0 || j == 16;
            line->SetOpacity(edge ? .98f : .34f);
            D2D1_POINT_2F prev{x, y};
            for (int k = 1; k <= span; ++k) {
                float u = float(k) / span;
                float wave = sinf(2 * Pi * (1.56f * u - .49f * v) - t * 3.2f) +
                             .32f * sinf(2 * Pi * (u + v * .7f) + t * 2);
                D2D1_POINT_2F p{x + k, y + amplitudes[k - 1] * wave};
                dc->DrawLine(prev, p, line.get(), edge ? 1.48f : .92f);
                prev = p;
            }
        }
        if (phase == Waiting || phase == Sending) {
            com_ptr<ID2D1SolidColorBrush> pen;
            check_hresult(dc->CreateSolidColorBrush(ColorF(0xffffff), pen.put()));
            for (int i = -1; i <= 1; ++i) {
                float u = phase == Sending ? fmodf(pulse + .065f * i + 1, 1.f) : .5f + .215f * i;
                float intensity = phase == Sending ? sinf(Pi * u) : .58f + .4f * sinf(5 * t - 1.55f * i);
                glow(dc, x + span * u, y, 9, 9, blue, intensity * a * .8f);
                pen->SetColor(ColorF(0xf0ffff, a * intensity));
                dc->FillEllipse(Ellipse(Point2F(x + span * u, y), 2.1f, 2.1f), pen.get());
            }
        }
    }
};
} // namespace frost
