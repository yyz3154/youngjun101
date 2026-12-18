package io.github.yyz3154.freejobs;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.text.TextPaint;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/**
 * 홈 화면 위젯에 그릴 주간 격자 시간표 비트맵 렌더러.
 *
 * - 열: 월 화 수 목 금 토 일 7열 (앱의 '주간 표'와 같은 순서, 월=0 .. 일=6)
 * - 행: 왼쪽 시각 눈금. 기본 09~22시이고, 일정이 9시 이전(6~8시)이나 22시 이후(23시)에 걸치면
 *   자동으로 위아래 시간 범위를 넓힌다.
 * - 일정 블록: 카테고리(학교 방과후/개인 레슨/동호회·모임/운동·기타)별 밝은 컬러의 둥근 사각형 +
 *   흰색 굵은 글씨(일정명, 아래에 메모/장소). 시작·종료 시각에 비례해 위치·높이를 정한다.
 * - 같은 요일에 시간이 겹치는 일정은 가로로 나란히 배치한다.
 * - 빈 시간표여도 격자를 그리고 가운데에 "등록된 일정이 없습니다 · 눌러서 추가" 안내를 표시한다.
 */
final class WidgetGridRenderer {

    static final String[] DAY_LABELS = {"월", "화", "수", "목", "금", "토", "일"};

    private static final int[] PAL_SCHOOL = {0xFF22C3BE, 0xFF8BCB3C, 0xFF1BAFC7, 0xFF7DC642};
    private static final int[] PAL_LESSON = {0xFF86CD3F, 0xFF7BC843, 0xFF93D24B, 0xFF6FC24A};
    private static final int[] PAL_CLUB = {0xFFF5A623, 0xFFF2B233, 0xFFEE9B2E, 0xFFF08C2E};
    private static final int[] PAL_HEALTH = {0xFF7C6BF2, 0xFF8B5CF6, 0xFF6C7BF5, 0xFF9B6BF2};

    private static final int COLOR_BG = 0xFFFFFFFF;
    private static final int COLOR_GRID_LINE = 0xFFE8ECF1;
    private static final int COLOR_TODAY_COL = 0xFFF4F9FF;
    private static final int COLOR_DAY = 0xFF8B95A1;
    private static final int COLOR_DAY_TODAY = 0xFF3182F6;
    private static final int COLOR_TIME = 0xFF8B95A1;
    private static final int COLOR_EMPTY_TITLE = 0xFF4E5968;
    private static final int COLOR_EMPTY_CTA = 0xFF3182F6;
    private static final int COLOR_EMPTY_BORDER = 0xFFDFE6EE;

    static final int DEFAULT_START_HOUR = 9;
    static final int DEFAULT_END_HOUR = 22;

    private WidgetGridRenderer() {
    }

    /** 일정이 걸친 시간에 맞춰 격자에 표시할 시각 범위(시작 시, 끝 시)를 정한다. 기본 09~22시. */
    static int[] hourRange(List<ScheduleWidgetProvider.Item> items) {
        int startHour = DEFAULT_START_HOUR;
        int endHour = DEFAULT_END_HOUR;
        if (items != null) {
            for (ScheduleWidgetProvider.Item it : items) {
                if (it == null || it.name == null || it.name.isEmpty()) {
                    continue;
                }
                boolean hasDay = false;
                for (boolean b : it.days) {
                    if (b) {
                        hasDay = true;
                        break;
                    }
                }
                if (!hasDay) {
                    continue;
                }
                int s = ScheduleWidgetProvider.toMinutes(it.start);
                int e = ScheduleWidgetProvider.toMinutes(it.end);
                if (e <= s) {
                    e = s + 60;
                }
                int sh = Math.max(0, Math.min(23, s / 60));
                int eh = Math.max(1, Math.min(24, (e + 59) / 60));
                if (sh < startHour) {
                    startHour = sh;
                }
                if (eh > endHour) {
                    endHour = eh;
                }
            }
        }
        if (endHour <= startHour) {
            endHour = Math.min(24, startHour + 1);
        }
        return new int[]{startHour, endHour};
    }

    /** 카테고리와 이름으로 일정 블록 색을 고른다(같은 이름은 항상 같은 색). */
    static int colorFor(String cat, String name) {
        int[] pal;
        if ("lesson".equals(cat)) {
            pal = PAL_LESSON;
        } else if ("club".equals(cat)) {
            pal = PAL_CLUB;
        } else if ("health".equals(cat)) {
            pal = PAL_HEALTH;
        } else {
            pal = PAL_SCHOOL;
        }
        int h = name == null ? 0 : name.hashCode();
        return pal[(h & 0x7fffffff) % pal.length];
    }

    static Bitmap render(List<ScheduleWidgetProvider.Item> items, int width, int height,
                         float density, int todayIdx) {
        int w = Math.max(1, width);
        int h = Math.max(1, height);
        Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(bmp);
        c.drawColor(COLOR_BG);

        float dp = density;
        float padL = 2f * dp;
        float padR = 2f * dp;
        float padT = 2f * dp;
        float padB = 2f * dp;
        float labelW = 22f * dp;
        float headerH = 20f * dp;

        float gridL = padL + labelW;
        float gridR = w - padR;
        float gridT = padT + headerH;
        float gridB = h - padB;
        float gridW = gridR - gridL;
        float gridH = gridB - gridT;
        if (gridW < 40f * dp || gridH < 40f * dp) {
            return bmp;
        }
        float colW = gridW / 7f;

        List<ScheduleWidgetProvider.Item> list = items == null
                ? new ArrayList<ScheduleWidgetProvider.Item>() : items;
        int[] range = hourRange(list);
        int startHour = range[0];
        int endHour = range[1];
        int hourCount = Math.max(1, endHour - startHour);
        float rowH = gridH / hourCount;

        // 오늘 요일 열 옅은 배경
        if (todayIdx >= 0 && todayIdx < 7) {
            Paint tint = new Paint();
            tint.setColor(COLOR_TODAY_COL);
            c.drawRect(gridL + todayIdx * colW, gridT,
                    gridL + (todayIdx + 1) * colW, gridB, tint);
        }

        // 격자선
        Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
        line.setStyle(Paint.Style.STROKE);
        line.setColor(COLOR_GRID_LINE);
        line.setStrokeWidth(Math.max(1f, 0.9f * dp));
        for (int d = 0; d <= 7; d++) {
            float x = gridL + d * colW;
            c.drawLine(x, gridT, x, gridB, line);
        }
        for (int hr = startHour; hr <= endHour; hr++) {
            float y = gridT + (hr - startHour) * rowH;
            c.drawLine(gridL, y, gridR, y, line);
        }

        // 요일 머리글 (오늘은 파란색·굵게)
        Paint dayPaint = textPaint(9.5f * dp, COLOR_DAY, Typeface.NORMAL);
        dayPaint.setTextAlign(Paint.Align.CENTER);
        Paint dayToday = textPaint(9.5f * dp, COLOR_DAY_TODAY, Typeface.BOLD);
        dayToday.setTextAlign(Paint.Align.CENTER);
        for (int d = 0; d < 7; d++) {
            c.drawText(DAY_LABELS[d], gridL + (d + 0.5f) * colW,
                    padT + headerH * 0.70f, d == todayIdx ? dayToday : dayPaint);
        }

        // 왼쪽 시각 눈금
        Paint timePaint = textPaint(8.5f * dp, COLOR_TIME, Typeface.NORMAL);
        timePaint.setTextAlign(Paint.Align.RIGHT);
        for (int hr = startHour; hr <= endHour; hr++) {
            float y = gridT + (hr - startHour) * rowH;
            float baseline = y + 8.5f * dp * 0.36f;
            if (hr == endHour) {
                baseline = Math.min(baseline, gridB - 1f * dp);
            }
            if (hr == startHour) {
                baseline = Math.max(baseline, padT + headerH * 0.86f);
            }
            c.drawText(String.valueOf(hr), gridL - 5f * dp, baseline, timePaint);
        }

        // 일정 블록
        for (int d = 0; d < 7; d++) {
            drawDayBlocks(c, list, d, gridL, gridT, gridB, colW, rowH, startHour, dp);
        }

        // 빈 시간표 안내
        if (list.isEmpty()) {
            drawEmptyNotice(c, gridL, gridT, gridW, gridH, dp);
        }
        return bmp;
    }

    // ── 일정 블록 ──────────────────────────────────────────────────

    private static class Placed {
        ScheduleWidgetProvider.Item item;
        int lane;
        int lanes;
        int startMin;
        int endMin;
    }

    private static void drawDayBlocks(Canvas c, List<ScheduleWidgetProvider.Item> items, int day,
                                      float gridL, float gridT, float gridB, float colW,
                                      float rowH, int startHour, float dp) {
        List<Placed> dayItems = new ArrayList<>();
        for (ScheduleWidgetProvider.Item it : items) {
            if (it == null || it.name == null || it.name.isEmpty()) {
                continue;
            }
            if (day < 0 || day >= 7 || !it.days[day]) {
                continue;
            }
            int s = ScheduleWidgetProvider.toMinutes(it.start);
            int e = ScheduleWidgetProvider.toMinutes(it.end);
            if (e <= s) {
                e = s + 60;
            }
            Placed p = new Placed();
            p.item = it;
            p.startMin = s;
            p.endMin = e;
            p.lane = 0;
            p.lanes = 1;
            dayItems.add(p);
        }
        if (dayItems.isEmpty()) {
            return;
        }
        Collections.sort(dayItems, new Comparator<Placed>() {
            @Override
            public int compare(Placed a, Placed b) {
                int cmp = Integer.compare(a.startMin, b.startMin);
                if (cmp != 0) {
                    return cmp;
                }
                cmp = Integer.compare(b.endMin, a.endMin);
                return cmp != 0 ? cmp : a.item.name.compareTo(b.item.name);
            }
        });

        int n = dayItems.size();
        int[] lanes = new int[n];
        int[] laneEnds = new int[n];
        int usedLanes = 0;
        for (int i = 0; i < n; i++) {
            int s = dayItems.get(i).startMin;
            int e = dayItems.get(i).endMin;
            int lane = 0;
            while (lane < usedLanes && laneEnds[lane] > s) {
                lane++;
            }
            if (lane == usedLanes) {
                usedLanes++;
            }
            lanes[i] = lane;
            laneEnds[lane] = e;
        }
        // 서로 겹치는 구간 묶음마다 나란히 놓을 칸 수를 정한다.
        int i = 0;
        while (i < n) {
            int j = i;
            int clusterEnd = dayItems.get(i).endMin;
            int maxLane = lanes[i];
            while (j + 1 < n && dayItems.get(j + 1).startMin < clusterEnd) {
                j++;
                clusterEnd = Math.max(clusterEnd, dayItems.get(j).endMin);
                maxLane = Math.max(maxLane, lanes[j]);
            }
            int laneCount = maxLane + 1;
            for (int k = i; k <= j; k++) {
                dayItems.get(k).lane = lanes[k];
                dayItems.get(k).lanes = laneCount;
            }
            i = j + 1;
        }

        float cellL = gridL + day * colW;
        float gridTop = gridT;
        float gridBottom = gridB;
        for (Placed p : dayItems) {
            float laneW = colW / p.lanes;
            float left = cellL + p.lane * laneW + 1.2f * dp;
            float right = cellL + (p.lane + 1) * laneW - 1.2f * dp;
            if (right - left < 3f * dp) {
                continue;
            }
            float sClamped = Math.max(startHour * 60, Math.min(p.startMin, (startHour + 24) * 60));
            float eClamped = Math.max(p.endMin, p.startMin + 1);
            float top = gridTop + (sClamped - startHour * 60) / 60f * rowH + 0.8f * dp;
            float bottom = gridTop + (eClamped - startHour * 60) / 60f * rowH - 0.8f * dp;
            top = Math.max(gridTop, top);
            bottom = Math.min(gridBottom, bottom);
            if (bottom - top < 10f * dp) {
                bottom = Math.min(gridBottom, top + 10f * dp);
            }
            if (bottom - top < 4f * dp) {
                continue;
            }

            Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
            fill.setColor(colorFor(p.item.cat, p.item.name));
            fill.setStyle(Paint.Style.FILL);
            RectF rect = new RectF(left, top, right, bottom);
            float radius = 5f * dp;
            c.drawRoundRect(rect, radius, radius, fill);

            drawBlockText(c, rect, p.item, laneW, dp);
        }
    }

    private static void drawBlockText(Canvas c, RectF rect, ScheduleWidgetProvider.Item item,
                                      float laneW, float dp) {
        float insetH = 1.5f * dp;
        float maxW = (rect.right - rect.left) - insetH * 2f;
        float availH = (rect.bottom - rect.top) - 3f * dp;
        if (maxW < 6f * dp || availH < 6f * dp) {
            return;
        }
        String name = item.name == null ? "" : item.name;
        String memo = item.memo == null ? "" : item.memo.trim();
        float baseSize = Math.max(9f * dp, Math.min(13.5f * dp, laneW * 0.29f));
        float minSize = 7.5f * dp;

        TextPaint namePaint = null;
        TextPaint memoPaint = null;
        List<String> nameLines = null;
        List<String> memoLines = new ArrayList<>();
        float nameLH = 0;
        float memoLH = 0;

        // 블록 높이에 맞춰 글자를 조금씩 줄이며 일정명(+메모)이 다 들어가는 가장 큰 크기를 찾는다.
        // 1차: 메모까지 전부 들어가는 크기, 2차: 일정명이 들어가는 크기(남는 칸에 메모 일부)
        for (int pass = 0; pass < 2 && nameLines == null; pass++) {
            boolean requireFullMemo = (pass == 0) && !memo.isEmpty();
            for (float size = baseSize; size >= minSize - 0.01f; size -= 0.5f * dp) {
                TextPaint np = textPaint(size, 0xFFFFFFFF, Typeface.BOLD);
                np.setTextAlign(Paint.Align.CENTER);
                float nlh = size * 1.10f;
                if (nlh > availH) {
                    continue;
                }
                List<String> all = wrapLines(name, np, maxW, 100);
                if (all.isEmpty()) {
                    continue;
                }
                int maxNameLines = Math.max(1, (int) Math.floor(availH / nlh));
                if (all.size() > maxNameLines) {
                    continue;
                }
                TextPaint mp = null;
                float mlh = 0;
                List<String> memoFull = new ArrayList<>();
                if (!memo.isEmpty()) {
                    float msize = Math.max(6.5f * dp, Math.min(10.5f * dp, size * 0.78f));
                    mp = textPaint(msize, 0xE6FFFFFF, Typeface.NORMAL);
                    mp.setTextAlign(Paint.Align.CENTER);
                    mlh = msize * 1.12f;
                    memoFull = wrapLines(memo, mp, maxW, 100);
                }
                float remain = availH - all.size() * nlh - 1.5f * dp;
                int memoFit = (!memoFull.isEmpty() && remain > 0)
                        ? (int) Math.floor(remain / mlh) : 0;
                if (requireFullMemo && memoFit < memoFull.size()) {
                    continue;
                }
                namePaint = np;
                memoPaint = mp;
                nameLH = nlh;
                memoLH = mlh;
                nameLines = all;
                if (memoFit > 0) {
                    memoLines = wrapLines(memo, mp, maxW, memoFit);
                }
                break;
            }
        }
        if (nameLines == null) {
            // 최소 크기에서도 다 안 들어가면 말줄임으로 채운다.
            float size = Math.max(6.5f * dp, Math.min(baseSize, availH * 0.9f));
            namePaint = textPaint(size, 0xFFFFFFFF, Typeface.BOLD);
            namePaint.setTextAlign(Paint.Align.CENTER);
            nameLH = size * 1.10f;
            int maxNameLines = Math.max(1, (int) Math.floor(availH / nameLH));
            nameLines = wrapLines(name, namePaint, maxW, maxNameLines);
            memoLines = new ArrayList<>();
        }

        float totalH = nameLines.size() * nameLH;
        if (!memoLines.isEmpty()) {
            totalH += 1.5f * dp + memoLines.size() * memoLH;
        }
        float y = rect.top + Math.max(1.5f * dp, ((rect.bottom - rect.top) - totalH) / 2f);
        float cx = (rect.left + rect.right) / 2f;

        c.save();
        c.clipRect(rect.left + 0.5f * dp, rect.top, rect.right - 0.5f * dp, rect.bottom);
        Paint.FontMetrics fm = namePaint.getFontMetrics();
        for (String line : nameLines) {
            float baseline = y + nameLH * 0.5f - (fm.ascent + fm.descent) / 2f;
            c.drawText(line, cx, baseline, namePaint);
            y += nameLH;
        }
        if (!memoLines.isEmpty()) {
            y += 1.5f * dp;
            Paint.FontMetrics mfm = memoPaint.getFontMetrics();
            for (String line : memoLines) {
                float baseline = y + memoLH * 0.5f - (mfm.ascent + mfm.descent) / 2f;
                c.drawText(line, cx, baseline, memoPaint);
                y += memoLH;
            }
        }
        c.restore();
    }

    // ── 빈 시간표 안내 ─────────────────────────────────────────────

    private static void drawEmptyNotice(Canvas c, float gridL, float gridT,
                                        float gridW, float gridH, float dp) {
        String title = "등록된 일정이 없습니다";
        String cta = "눌러서 추가";
        float s1 = 12.5f * dp;
        float s2 = 11f * dp;
        Paint p1 = textPaint(s1, COLOR_EMPTY_TITLE, Typeface.BOLD);
        p1.setTextAlign(Paint.Align.CENTER);
        Paint p2 = textPaint(s2, COLOR_EMPTY_CTA, Typeface.BOLD);
        p2.setTextAlign(Paint.Align.CENTER);

        float w1 = p1.measureText(title);
        float w2 = p2.measureText(cta);
        float padX = 14f * dp;
        float padY = 10f * dp;
        float gap = 4f * dp;
        float boxW = Math.max(w1, w2) + padX * 2f;
        boxW = Math.min(boxW, gridW - 12f * dp);
        float boxH = padY * 2f + s1 * 1.15f + gap + s2 * 1.15f;
        float cx = gridL + gridW / 2f;
        float cy = gridT + gridH / 2f;
        RectF box = new RectF(cx - boxW / 2f, cy - boxH / 2f, cx + boxW / 2f, cy + boxH / 2f);

        Paint bg = new Paint(Paint.ANTI_ALIAS_FLAG);
        bg.setColor(0xF7FFFFFF);
        bg.setStyle(Paint.Style.FILL);
        float radius = 14f * dp;
        c.drawRoundRect(box, radius, radius, bg);
        Paint border = new Paint(Paint.ANTI_ALIAS_FLAG);
        border.setColor(COLOR_EMPTY_BORDER);
        border.setStyle(Paint.Style.STROKE);
        border.setStrokeWidth(Math.max(1f, dp));
        c.drawRoundRect(box, radius, radius, border);

        Paint.FontMetrics fm1 = p1.getFontMetrics();
        float y1 = box.top + padY;
        float baseline1 = y1 - fm1.ascent;
        c.drawText(title, cx, baseline1, p1);

        Paint.FontMetrics fm2 = p2.getFontMetrics();
        float y2 = y1 + s1 * 1.15f + gap;
        float baseline2 = y2 - fm2.ascent;
        c.drawText(cta, cx, baseline2, p2);
    }

    // ── 글자 줄바꿈 도우미 ──────────────────────────────────────────

    private static TextPaint textPaint(float sizePx, int color, int style) {
        TextPaint p = new TextPaint(Paint.ANTI_ALIAS_FLAG | Paint.SUBPIXEL_TEXT_FLAG);
        p.setTypeface(Typeface.create("sans-serif", style));
        p.setTextSize(sizePx);
        p.setColor(color);
        return p;
    }

    /**
     * 글자를 폭에 맞춰 줄바꿈한다. maxLines를 넘으면 마지막 줄 끝을 "…"로 줄인다.
     * 한글은 글자 단위로 줄바꿈한다.
     */
    static List<String> wrapLines(String text, Paint paint, float maxWidth, int maxLines) {
        List<String> out = new ArrayList<>();
        if (text == null || maxLines <= 0) {
            return out;
        }
        String[] paragraphs = text.replace("\r", "").split("\n", -1);
        for (String raw : paragraphs) {
            String s = raw.trim();
            if (s.isEmpty()) {
                continue;
            }
            int idx = 0;
            int len = s.length();
            while (idx < len && out.size() < maxLines) {
                int end = idx + 1;
                while (end <= len && paint.measureText(s.substring(idx, end)) <= maxWidth) {
                    end++;
                }
                end--;
                if (end <= idx) {
                    end = idx + 1;
                }
                boolean more = end < len;
                String line = s.substring(idx, end);
                if (more && out.size() == maxLines - 1) {
                    line = ellipsize(s.substring(idx), paint, maxWidth);
                    out.add(line);
                    idx = len;
                    break;
                }
                out.add(line);
                idx = end;
            }
            if (out.size() >= maxLines) {
                break;
            }
        }
        return out;
    }

    private static String ellipsize(String rest, Paint paint, float maxWidth) {
        String dots = "…";
        float ew = paint.measureText(dots);
        int n = rest.length();
        while (n > 0 && paint.measureText(rest.substring(0, n)) + ew > maxWidth) {
            n--;
        }
        if (n <= 0) {
            return dots;
        }
        return rest.substring(0, n).trim() + dots;
    }
}
