package com.phoneaudio.bridge;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;

/** Bộ icon nét dùng chung (cùng hình với icon SVG của trang web), vẽ trong khung 24x24. */
final class Icon extends Drawable {

    static final int MIC = 0;
    static final int SPEAKER = 1;
    static final int PLAY = 2;
    static final int STOP = 3;
    static final int SEARCH = 4;

    private final int type;
    private final Paint stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int sizePx;

    Icon(int type, int color, int sizePx) {
        this.type = type;
        this.sizePx = sizePx;
        stroke.setStyle(Paint.Style.STROKE);
        stroke.setStrokeCap(Paint.Cap.ROUND);
        stroke.setStrokeJoin(Paint.Join.ROUND);
        stroke.setStrokeWidth(2f);
        fill.setStyle(Paint.Style.FILL);
        setColor(color);
    }

    void setColor(int color) {
        stroke.setColor(color);
        fill.setColor(color);
        invalidateSelf();
    }

    @Override
    public int getIntrinsicWidth() {
        return sizePx;
    }

    @Override
    public int getIntrinsicHeight() {
        return sizePx;
    }

    @Override
    public void draw(Canvas canvas) {
        Rect b = getBounds();
        canvas.save();
        canvas.translate(b.left, b.top);
        canvas.scale(b.width() / 24f, b.height() / 24f);
        switch (type) {
            case MIC: {
                canvas.drawRoundRect(new RectF(9, 3, 15, 14), 3, 3, stroke);
                canvas.drawArc(new RectF(5, 4, 19, 18), 0, 180, false, stroke);
                canvas.drawLine(12, 18, 12, 21, stroke);
                break;
            }
            case SPEAKER: {
                Path p = new Path();
                p.moveTo(4, 9);
                p.lineTo(4, 15);
                p.lineTo(8, 15);
                p.lineTo(13, 19);
                p.lineTo(13, 5);
                p.lineTo(8, 9);
                p.close();
                canvas.drawPath(p, stroke);
                canvas.drawArc(new RectF(8, 7, 18, 17), -45, 90, false, stroke);
                canvas.drawArc(new RectF(4.5f, 3.5f, 21.5f, 20.5f), -45, 90, false, stroke);
                break;
            }
            case PLAY: {
                Path p = new Path();
                p.moveTo(8, 5);
                p.lineTo(8, 19);
                p.lineTo(19, 12);
                p.close();
                canvas.drawPath(p, fill);
                break;
            }
            case STOP: {
                canvas.drawRoundRect(new RectF(6, 6, 18, 18), 2, 2, fill);
                break;
            }
            case SEARCH: {
                canvas.drawCircle(11, 11, 6, stroke);
                canvas.drawLine(15.5f, 15.5f, 20, 20, stroke);
                break;
            }
            default:
                break;
        }
        canvas.restore();
    }

    @Override
    public void setAlpha(int alpha) {
        stroke.setAlpha(alpha);
        fill.setAlpha(alpha);
    }

    @Override
    public void setColorFilter(ColorFilter colorFilter) {
        stroke.setColorFilter(colorFilter);
        fill.setColorFilter(colorFilter);
    }

    @Override
    @SuppressWarnings("deprecation")
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
