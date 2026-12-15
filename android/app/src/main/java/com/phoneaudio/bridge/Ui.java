package com.phoneaudio.bridge;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.animation.PathInterpolator;
import android.widget.TextView;

/**
 * Token + kit giao diện (cùng giá trị với pc/web/tokens.css, DECISIONS D-008/D-009).
 * Mọi màu, cỡ, chuyển động của ứng dụng lấy từ đây; không gõ cứng ở màn hình.
 */
final class Ui {

    // màu
    static final int BG = 0xFFFFFFFF;
    static final int SURFACE = 0xFFFFFFFF;
    static final int SURFACE_SOFT = 0xFFF6F8FB;
    static final int TEXT = 0xFF0F172A;
    static final int TEXT_2 = 0xFF475569;
    static final int MUTED = 0xFF94A3B8;
    static final int BORDER = 0xFFE6E9EE;
    static final int BRAND = 0xFF2563EB;
    static final int BRAND_SOFT = 0xFFEEF3FF;
    static final int ST_OK = 0xFF16A34A;
    static final int ST_WAIT = 0xFFB45309;
    static final int ST_ERR = 0xFFB91C1C;

    // kích thước (dp / sp)
    static final int H_CTRL = 40;      // --h-ctrl mobile
    static final int R_CTRL = 8;       // --r-ctrl
    static final int R_CARD = 12;      // --r-card
    static final int GAP = 12;         // --gap
    static final int PAD_CARD = 16;    // --pad-card
    static final int FS_BODY = 13;
    static final int FS_TITLE = 17;
    static final int FS_SMALL = 12;

    // chuyển động
    static final long T_FAST = 120;
    static final long T_BASE = 180;

    static PathInterpolator easeApple() {
        return new PathInterpolator(0.2f, 0.9f, 0.25f, 1f);
    }

    private final Context ctx;

    Ui(Context ctx) {
        this.ctx = ctx;
    }

    int dp(float v) {
        return Math.round(v * ctx.getResources().getDisplayMetrics().density);
    }

    GradientDrawable shape(int color, int radiusDp, int strokeColor) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        if (strokeColor != 0) {
            d.setStroke(dp(1), strokeColor);
        }
        return d;
    }

    /** Ma trận trạng thái: chạm = gợn nhạt; nút chính giữ nền brand và chữ trắng ở mọi trạng thái. */
    Drawable ctlBackground(boolean primary, boolean selected) {
        int bg = primary ? BRAND : (selected ? BRAND_SOFT : SURFACE);
        int border = primary ? BRAND : (selected ? BRAND_SOFT : BORDER);
        int ripple = primary ? 0x22FFFFFF : 0x140F172A;
        return new RippleDrawable(ColorStateList.valueOf(ripple), shape(bg, R_CTRL, border), null);
    }

    TextView text(String s, int sp, int color, boolean bold) {
        TextView t = new TextView(ctx);
        t.setText(s);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        t.setTypeface(bold ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
        return t;
    }

    /** Control chuẩn: icon + 1-2 chữ, cao H_CTRL. */
    TextView ctl(String label, int iconType, boolean primary) {
        TextView t = text(label, FS_BODY + 1, primary ? 0xFFFFFFFF : TEXT_2, true);
        t.setGravity(Gravity.CENTER);
        t.setMinHeight(dp(H_CTRL));
        t.setPadding(dp(14), 0, dp(14), 0);
        t.setClickable(true);
        t.setFocusable(true);
        t.setCompoundDrawablePadding(dp(8));
        setIcon(t, iconType, primary ? 0xFFFFFFFF : TEXT_2);
        t.setBackground(ctlBackground(primary, false));
        return t;
    }

    void setIcon(TextView t, int iconType, int color) {
        if (iconType < 0) {
            t.setCompoundDrawablesRelativeWithIntrinsicBounds(null, null, null, null);
            return;
        }
        Icon icon = new Icon(iconType, color, dp(16));
        icon.setBounds(0, 0, dp(16), dp(16));
        t.setCompoundDrawablesRelative(icon, null, null, null);
    }

    /** Mục chọn (chip): đang chọn = nền brand-soft + chữ brand, không viền đậm (luật A7). */
    void styleChip(TextView chip, int iconType, boolean selected) {
        int fg = selected ? BRAND : TEXT_2;
        chip.setTextColor(fg);
        setIcon(chip, iconType, fg);
        chip.setBackground(ctlBackground(false, selected));
    }
}
