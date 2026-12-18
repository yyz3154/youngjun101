package io.github.yyz3154.freejobs;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.text.TextPaint;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.regex.Pattern;

/**
 * 홈 화면 위젯에 그릴 주간 격자 시간표 비트맵 렌더러 (v8).
 *
 * - 5가지 테마(white / toss / glass / dark / warm)를 지원한다.
 * - white는 화이트 미니멀 + 오늘 날짜 파란 뱃지, toss는 토스 모던 블루,
 *   glass는 반투명 글래스, dark는 다크 모드, warm은 웜 베이지.
 * - 상단 드롭다운·⚙️·↻는 네이티브 레이아웃이 그리고, 이 비트맵은 격자와 일정 블록만 그린다.
 * - 일정 블록 색상은 item.color(유효한 #RRGGBB)가 있으면 최우선 사용하고 없으면 카테고리/해시 기본 색상.
 * - 일정 글자는 단어(공백) 단위로 줄바꿈하며, 한 단어가 칸보다 넓으면 6자 이상 균형 분할,
 *   그보다 짧으면 말줄임(…)으로 처리해 고립 단어·1~2자 떨어짐을 막는다.
 */
final class WidgetGridRenderer {

    static final String THEME_WHITE = "white";
    static final String THEME_TOSS = "toss";
    static final String THEME_GLASS = "glass";
    static final String THEME_DARK = "dark";
    static final String THEME_WARM = "warm";

    static final String[] DAY_LABELS = {"월", "화", "수", "목", "금", "토", "일"};
    private static final Pattern HEX_COLOR = Pattern.compile("^#[0-9a-fA-F]{6}$");

    static final int DEFAULT_START_HOUR = 9;
    static final int DEFAULT_END_HOUR = 22;

    private WidgetGridRenderer() {
    }

    static String normalizeTheme(String raw) {
        String t = raw == null ? "" : raw.trim();
        if (THEME_TOSS.equals(t) || THEME_GLASS.equals(t) || THEME_DARK.equals(t)
                || THEME_WARM.equals(t) || THEME_WHITE.equals(t)) {
            return t;
        }
        return THEME_WHITE;
    }

    // ── 테마 정의 ──────────────────────────────────────────────────

    private static final class Theme {
        String key;
        float headerH;
        float dayCyOff;
        boolean badge;
        int badgeColor;
        float labelW;
        float dayFont;
        float timeFont;
        int gridLine;
        int todayCol;
        int dayColor;
        int dayToday;
        int timeColor;
        float blockRadius;
        float blockInsetX;
        float blockInsetY;
        float blockPadX;
        float blockPadY;
        float titleFont;
        float titleMin;
        float memoFont;
        float memoMin;
        int titleColor;
        int memoColor;
        int blockAlpha;
        int[] palSchool;
        int[] palLesson;
        int[] palClub;
        int[] palHealth;
        int emptyBg;
        int emptyBorder;
        int emptyTitle;
        int emptyCta;
    }

    private static Theme theme(String key) {
        String k = normalizeTheme(key);
        Theme t = new Theme();
        t.key = k;
        t.labelW = 22f;
        t.dayFont = 10.5f;
        t.timeFont = 9.0f;
        t.blockInsetX = 0.75f;
        t.blockInsetY = 0.75f;
        t.blockPadX = 2.8f;
        t.blockPadY = 4.0f;
        t.titleFont = 10.0f;
        t.titleMin = 9.0f;
        t.memoFont = 8.4f;
        t.memoMin = 8.0f;
        t.titleColor = 0xFFFFFFFF;
        t.blockAlpha = 255;
        t.emptyBg = 0xF7FFFFFF;
        t.emptyBorder = 0xFFDFE6EE;
        t.emptyTitle = 0xFF4E5968;
        t.emptyCta = 0xFF3182F6;

        if (THEME_TOSS.equals(k)) {
            t.headerH = 38f;
            t.dayCyOff = 28f;
            t.badge = true;
            t.badgeColor = 0xFF3182F6;
            t.gridLine = 0xFFEEF1F5;
            t.todayCol = 0xFFF2F8FF;
            t.dayColor = 0xFF8B95A1;
            t.dayToday = 0xFF3182F6;
            t.timeColor = 0xFFA3ACB8;
            t.blockRadius = 6f;
            t.memoColor = 0xE4FFFFFF;
            t.palSchool = new int[]{0xFF2CB8CC, 0xFF0FB5C9, 0xFF5B93F7, 0xFF7D84F5};
            t.palLesson = new int[]{0xFFFF8578, 0xFFFF9C84, 0xFFF77870, 0xFFFF9284};
            t.palClub = new int[]{0xFF7C6BF2, 0xFF8B7CF6, 0xFF6C7BF5, 0xFF9A8BF2};
            t.palHealth = new int[]{0xFFFFB020, 0xFFF5A623, 0xFFFFC14D, 0xFFF2A93B};
        } else if (THEME_GLASS.equals(k)) {
            t.headerH = 24f;
            t.dayCyOff = 13f;
            t.badge = false;
            t.badgeColor = 0xFF2E6BFF;
            t.gridLine = 0x181E2D50;
            t.todayCol = 0x6EFFFFFF;
            t.dayColor = 0xEB3A4866;
            t.dayToday = 0xFF2E6BFF;
            t.timeColor = 0xD76B7891;
            t.blockRadius = 5f;
            t.memoColor = 0xE8FFFFFF;
            t.blockAlpha = 248;
            t.palSchool = new int[]{0xFF1FA9C9, 0xFF2FB5C4, 0xFF2FBDAE, 0xFF5B8DEF};
            t.palLesson = new int[]{0xFF8BC34A, 0xFF94CF49, 0xFF7CB342, 0xFF9CCC65};
            t.palClub = new int[]{0xFFFF8A65, 0xFFFFA25E, 0xFFF2795F, 0xFFFF9C6E};
            t.palHealth = new int[]{0xFF8B7CF6, 0xFF7C8CF8, 0xFF9A8BF2, 0xFF6E8BF5};
            t.emptyBg = 0xF2FFFFFF;
            t.emptyBorder = 0xCCFFFFFF;
            t.emptyTitle = 0xFF1B2333;
            t.emptyCta = 0xFF2E6BFF;
        } else if (THEME_DARK.equals(k)) {
            t.headerH = 38f;
            t.dayCyOff = 28f;
            t.badge = true;
            t.badgeColor = 0xFF3182F6;
            t.gridLine = 0xFF262933;
            t.todayCol = 0xFF1E2636;
            t.dayColor = 0xFFA7B0BF;
            t.dayToday = 0xFF5B9BFF;
            t.timeColor = 0xFF7F8898;
            t.blockRadius = 6f;
            t.memoColor = 0xE6FFFFFF;
            t.palSchool = new int[]{0xFF2CB8CC, 0xFF3182F6, 0xFF5B93F7, 0xFF4AC6B7};
            t.palLesson = new int[]{0xFF94CF49, 0xFF86C947, 0xFFA3D95B, 0xFF7BC843};
            t.palClub = new int[]{0xFFFF8578, 0xFFF59E0B, 0xFFFF9A84, 0xFFF2A93B};
            t.palHealth = new int[]{0xFF8B7CF6, 0xFFA78BFA, 0xFF7D84F5, 0xFF9A8BF2};
            t.emptyBg = 0xF7262933;
            t.emptyBorder = 0xFF3A3F4D;
            t.emptyTitle = 0xFFF2F4F6;
            t.emptyCta = 0xFF5B9BFF;
        } else if (THEME_WARM.equals(k)) {
            t.headerH = 38f;
            t.dayCyOff = 28f;
            t.badge = true;
            t.badgeColor = 0xFFC46A3A;
            t.gridLine = 0xFFEDE6D8;
            t.todayCol = 0xFFF3EBDC;
            t.dayColor = 0xFF6B5E52;
            t.dayToday = 0xFFB1572C;
            t.timeColor = 0xFF9B8D7D;
            t.blockRadius = 6f;
            t.memoColor = 0xE8FFFFFF;
            t.palSchool = new int[]{0xFF5B9BD5, 0xFF4A90C2, 0xFF4DB6AC, 0xFF64A8DE};
            t.palLesson = new int[]{0xFF94CF49, 0xFF8CC63F, 0xFF86B94A, 0xFF9ED164};
            t.palClub = new int[]{0xFFE07A5F, 0xFFD97757, 0xFFE68A6E, 0xFFD88A50};
            t.palHealth = new int[]{0xFF8B7CF6, 0xFF9A7BD6, 0xFF7D84F5, 0xFFB085D8};
            t.emptyBg = 0xFFF1EAE0;
            t.emptyBorder = 0xFFE0D4C2;
            t.emptyTitle = 0xFF4A4036;
            t.emptyCta = 0xFFC46A3A;
        } else {
            t.key = THEME_WHITE;
            t.headerH = 38f;
            t.dayCyOff = 28f;
            t.badge = true;
            t.badgeColor = 0xFF3182F6;
            t.gridLine = 0xFFF1F3F5;
            t.todayCol = 0xFFF8FAFF;
            t.dayColor = 0xFF6B7280;
            t.dayToday = 0xFF3182F6;
            t.timeColor = 0xFF9CA3AF;
            t.blockRadius = 5f;
            t.memoColor = 0xE4FFFFFF;
            t.palSchool = new int[]{0xFF5B9BD5, 0xFF4DB6AC, 0xFF4AC6B7, 0xFF64A8DE};
            t.palLesson = new int[]{0xFF94CF49, 0xFF8CC63F, 0xFF9ED164, 0xFF86C947};
            t.palClub = new int[]{0xFFF28B82, 0xFFF4A261, 0xFFEE8B74, 0xFFF0A35E};
            t.palHealth = new int[]{0xFF8B7CF6, 0xFF7C8CF8, 0xFF9A8BF2, 0xFF6E8BF5};
        }
        return t;
    }

    // ── 리소스/색상 도우미 (ScheduleWidgetProvider에서 사용) ──────

    static int cardBgRes(String key) {
        switch (normalizeTheme(key)) {
            case THEME_TOSS: return R.drawable.widget_card_bg_toss;
            case THEME_GLASS: return R.drawable.widget_card_bg_glass;
            case THEME_DARK: return R.drawable.widget_card_bg_dark;
            case THEME_WARM: return R.drawable.widget_card_bg_warm;
            default: return R.drawable.widget_card_bg;
        }
    }

    static int dropdownBgRes(String key) {
        switch (normalizeTheme(key)) {
            case THEME_TOSS: return R.drawable.widget_dd_pill_bg;
            case THEME_GLASS: return R.drawable.widget_dd_glass_bg;
            case THEME_DARK: return R.drawable.widget_dd_dark_bg;
            case THEME_WARM: return R.drawable.widget_dd_warm_bg;
            default: return R.drawable.widget_dd_plain_bg;
        }
    }

    static int dropdownTextColor(String key) {
        switch (normalizeTheme(key)) {
            case THEME_GLASS: return 0xFF1B2333;
            case THEME_DARK: return 0xFFF2F4F6;
            case THEME_WARM: return 0xFF4A4036;
            default: return 0xFF191F28;
        }
    }

    static int refreshIconRes(String key) {
        switch (normalizeTheme(key)) {
            case THEME_TOSS: return R.drawable.ic_widget_refresh_toss;
            case THEME_GLASS: return R.drawable.ic_widget_refresh_glass;
            case THEME_DARK: return R.drawable.ic_widget_refresh_dark;
            case THEME_WARM: return R.drawable.ic_widget_refresh_warm;
            default: return R.drawable.ic_widget_refresh_white;
        }
    }

    static int settingsIconRes(String key) {
        switch (normalizeTheme(key)) {
            case THEME_TOSS: return R.drawable.ic_widget_settings_toss;
            case THEME_GLASS: return R.drawable.ic_widget_settings_glass;
            case THEME_DARK: return R.drawable.ic_widget_settings_dark;
            case THEME_WARM: return R.drawable.ic_widget_settings_warm;
            default: return R.drawable.ic_widget_settings_white;
        }
    }

    /** 일정이 걸친 시간에 맞춰 격자에 표시할 시각 범위(시작 시, 끝 시). 기본 09~22시. */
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

    private static int parseHexColor(String raw) {
        if (raw == null) {
            return 0;
        }
        String s = raw.trim();
        if (!HEX_COLOR.matcher(s).matches()) {
            return 0;
        }
        try {
            return 0xFF000000 | Integer.parseInt(s.substring(1), 16);
        } catch (Exception e) {
            return 0;
        }
    }

    private static int withAlpha(int color, int alpha) {
        return (color & 0x00FFFFFF) | ((alpha & 0xFF) << 24);
    }

    /** item.color가 유효하면 그 색상을 우선 사용하고, 없으면 카테고리/이름 해시 기본 색상을 쓴다. */
    static int colorFor(ScheduleWidgetProvider.Item item, Theme theme) {
        int custom = parseHexColor(item == null ? null : item.color);
        if (custom != 0) {
            return custom;
        }
        String cat = item == null ? "" : item.cat;
        String name = item == null || item.name == null ? "" : item.name;
        int[] pal;
        if ("lesson".equals(cat)) {
            pal = theme.palLesson;
        } else if ("club".equals(cat)) {
            pal = theme.palClub;
        } else if ("health".equals(cat)) {
            pal = theme.palHealth;
        } else {
            pal = theme.palSchool;
        }
        int h = name.hashCode();
        int c = pal[(h & 0x7fffffff) % pal.length];
        return theme.blockAlpha < 255 ? withAlpha(c, theme.blockAlpha) : c;
    }

    // ── 렌더 진입점 ────────────────────────────────────────────────

    static Bitmap render(List<ScheduleWidgetProvider.Item> items, int width, int height,
                         float density, int todayIdx, String themeKey, String todayLabel) {
        Theme th = theme(themeKey);
        int w = Math.max(1, width);
        int h = Math.max(1, height);
        Bitmap bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        Canvas c = new Canvas(bmp);
        c.drawColor(Color.TRANSPARENT);

        float dp = density;
        float padL = 0f;
        float padR = 0f;
        float padT = 0f;
        float padB = 0f;
        float labelW = th.labelW * dp;
        float headerH = th.headerH * dp;

        float gridL = padL + labelW;
        float gridR = w - padR;
        float gridT = padT + headerH;
        float gridB = h - padB;
        float gridW = gridR - gridL;
        float gridH = gridB - gridT;
        if (gridW < 40f * dp || gridH < 30f * dp) {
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
            tint.setColor(th.todayCol);
            c.drawRect(gridL + todayIdx * colW, gridT,
                    gridL + (todayIdx + 1) * colW, gridB, tint);
        }

        // 격자선 (아주 연한 1px)
        Paint line = new Paint(Paint.ANTI_ALIAS_FLAG);
        line.setStyle(Paint.Style.STROKE);
        line.setColor(th.gridLine);
        line.setStrokeWidth(Math.max(1f, 0.45f * dp));
        for (int d = 0; d <= 7; d++) {
            float x = gridL + d * colW;
            c.drawLine(x, gridT, x, gridB, line);
        }
        for (int hr = startHour; hr <= endHour; hr++) {
            float y = gridT + (hr - startHour) * rowH;
            c.drawLine(gridL, y, gridR, y, line);
        }

        // 요일 머리글
        TextPaint dayPaint = textPaint(th.dayFont * dp, th.dayColor, Typeface.NORMAL);
        dayPaint.setTextAlign(Paint.Align.CENTER);
        TextPaint dayToday = textPaint(th.dayFont * dp, th.dayToday, Typeface.BOLD);
        dayToday.setTextAlign(Paint.Align.CENTER);
        float dayCy = padT + th.dayCyOff * dp;
        for (int d = 0; d < 7; d++) {
            TextPaint p = (d == todayIdx) ? dayToday : dayPaint;
            drawCenteredText(c, DAY_LABELS[d], gridL + (d + 0.5f) * colW, dayCy, p);
        }

        // 오늘 날짜 뱃지 (예: 12.18 금)
        if (th.badge && todayIdx >= 0 && todayIdx < 7 && todayLabel != null && !todayLabel.trim().isEmpty()) {
            String bt = todayLabel.trim();
            TextPaint badgePaint = textPaint(9f * dp, 0xFFFFFFFF, Typeface.BOLD);
            badgePaint.setTextAlign(Paint.Align.CENTER);
            float tw = badgePaint.measureText(bt);
            float bh = 15.5f * dp;
            float bw = Math.min(colW * 1.42f, tw + 10f * dp);
            float bcx = gridL + (todayIdx + 0.5f) * colW;
            float bx0 = bcx - bw / 2f;
            float by0 = padT + 1f * dp;
            Paint badgeBg = new Paint(Paint.ANTI_ALIAS_FLAG);
            badgeBg.setColor(th.badgeColor);
            badgeBg.setStyle(Paint.Style.FILL);
            c.drawRoundRect(new RectF(bx0, by0, bx0 + bw, by0 + bh), bh / 2f, bh / 2f, badgeBg);
            // 칸이 좁아도 뱃지 글자가 넘치지 않게 안쪽에 맞춘다.
            float safeSize = 9f * dp;
            while (safeSize > 6.5f * dp && badgePaint.measureText(bt) > bw - 3f * dp) {
                safeSize -= 0.4f * dp;
                badgePaint.setTextSize(safeSize);
            }
            drawCenteredText(c, bt, bcx, by0 + bh / 2f - 0.1f * dp, badgePaint);
        }

        // 왼쪽 시각 눈금
        Paint timePaint = textPaint(th.timeFont * dp, th.timeColor, Typeface.NORMAL);
        timePaint.setTextAlign(Paint.Align.RIGHT);
        Paint.FontMetrics tfm = timePaint.getFontMetrics();
        for (int hr = startHour; hr <= endHour; hr++) {
            float y = gridT + (hr - startHour) * rowH;
            float baseline = y - (tfm.ascent + tfm.descent) / 2f;
            if (hr == endHour) {
                baseline = Math.min(baseline, gridB - 1f * dp);
            }
            if (hr == startHour) {
                baseline = Math.max(baseline, gridT + 6.5f * dp);
            }
            c.drawText(String.valueOf(hr), gridL - 5f * dp, baseline, timePaint);
        }

        // 일정 블록
        for (int d = 0; d < 7; d++) {
            drawDayBlocks(c, list, d, gridL, gridT, gridB, colW, rowH, startHour, dp, th);
        }

        // 빈 시간표 안내
        if (list.isEmpty()) {
            drawEmptyNotice(c, gridL, gridT, gridW, gridH, dp, th);
        }
        return bmp;
    }

    private static void drawCenteredText(Canvas c, String text, float cx, float cy, Paint paint) {
        Paint.FontMetrics fm = paint.getFontMetrics();
        float baseline = cy - (fm.ascent + fm.descent) / 2f;
        c.drawText(text, cx, baseline, paint);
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
                                      float rowH, int startHour, float dp, Theme th) {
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
        for (Placed p : dayItems) {
            float laneW = colW / p.lanes;
            float left = cellL + p.lane * laneW + th.blockInsetX * dp;
            float right = cellL + (p.lane + 1) * laneW - th.blockInsetX * dp;
            if (right - left < 6f * dp) {
                continue;
            }
            float sClamped = Math.max(startHour * 60, p.startMin);
            float top = gridT + (sClamped - startHour * 60) / 60f * rowH + th.blockInsetY * dp;
            float bottom = gridT + (p.endMin - startHour * 60) / 60f * rowH - th.blockInsetY * dp;
            top = Math.max(gridT + th.blockInsetY * dp, top);
            bottom = Math.min(gridB - th.blockInsetY * dp, bottom);
            if (bottom - top < 6f * dp) {
                continue;
            }

            Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
            fill.setColor(colorFor(p.item, th));
            fill.setStyle(Paint.Style.FILL);
            RectF rect = new RectF(left, top, right, bottom);
            float radius = th.blockRadius * dp;
            c.drawRoundRect(rect, radius, radius, fill);

            drawBlockText(c, rect, p.item, dp, th);
        }
    }

    // ── 블록 글자: 단어 단위 균형 줄바꿈 ───────────────────────────

    private static class PlannedText {
        float sizeDp;
        List<String> lines;
        TextPaint paint;
    }

    private static float measure(Paint paint, String s) {
        if (s == null || s.isEmpty()) {
            return 0f;
        }
        return paint.measureText(s);
    }

    private static String joinWords(List<String> words) {
        if (words == null || words.isEmpty()) {
            return "";
        }
        if (words.size() == 1) {
            return words.get(0);
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < words.size(); i++) {
            if (i > 0) {
                sb.append(' ');
            }
            sb.append(words.get(i));
        }
        return sb.toString();
    }

    private static List<String> splitWords(String s) {
        List<String> out = new ArrayList<>();
        if (s == null) {
            return out;
        }
        String trimmed = s.trim();
        if (trimmed.isEmpty()) {
            return out;
        }
        String[] parts = trimmed.split("\\s+");
        for (String p : parts) {
            if (!p.isEmpty()) {
                out.add(p);
            }
        }
        return out;
    }

    /** 마지막 줄이 짧은 단어 하나로 고립되지 않게 앞 줄에서 한 단어 내려보내기. */
    private static List<String> orphanFix(List<String> lines, Paint paint, float maxW) {
        if (lines.size() >= 2 && lines.get(lines.size() - 1).indexOf(' ') < 0) {
            List<String> prev = splitWords(lines.get(lines.size() - 2));
            if (prev.size() >= 2) {
                String candidate = prev.get(prev.size() - 1) + " " + lines.get(lines.size() - 1);
                if (measure(paint, candidate) <= maxW) {
                    List<String> prevOut = new ArrayList<>(prev.subList(0, prev.size() - 1));
                    List<String> out = new ArrayList<>(lines.subList(0, lines.size() - 2));
                    out.add(joinWords(prevOut));
                    out.add(candidate);
                    return out;
                }
            }
        }
        return lines;
    }

    /** 공백(단어) 단위 줄바꿈. 단어 하나라도 칸보다 넓으면 null. */
    private static List<String> wrapStrict(String text, Paint paint, float maxW) {
        List<String> out = new ArrayList<>();
        String[] paragraphs = text.replace("\r", "").split("\n", -1);
        for (String raw : paragraphs) {
            List<String> toks = splitWords(raw);
            List<String> cur = new ArrayList<>();
            for (String tok : toks) {
                if (measure(paint, tok) > maxW) {
                    return null;
                }
                if (!cur.isEmpty()) {
                    List<String> cand = new ArrayList<>(cur);
                    cand.add(tok);
                    if (measure(paint, joinWords(cand)) > maxW) {
                        out.add(joinWords(cur));
                        cur = new ArrayList<>();
                    }
                }
                cur.add(tok);
            }
            if (!cur.isEmpty()) {
                out.add(joinWords(cur));
            }
        }
        if (out.isEmpty()) {
            return null;
        }
        return orphanFix(out, paint, maxW);
    }

    private static String ellipsize(String tok, Paint paint, float maxW) {
        String dots = "…";
        if (measure(paint, dots) > maxW) {
            return "";
        }
        int cp = tok.codePointCount(0, tok.length());
        int k = cp;
        while (k > 0) {
            String sub = tok.substring(0, tok.offsetByCodePoints(0, k));
            if (measure(paint, sub + dots) <= maxW) {
                break;
            }
            k--;
        }
        if (k <= 0) {
            return dots;
        }
        return tok.substring(0, tok.offsetByCodePoints(0, k)).trim() + dots;
    }

    /** 넘치는 단어 처리: 6자 이상이면 3자 이상씩 균형 분할, 아니면 말줄임(…). */
    private static List<String> wrapSoft(String text, Paint paint, float maxW) {
        List<String> out = new ArrayList<>();
        String[] paragraphs = text.replace("\r", "").split("\n", -1);
        for (String raw : paragraphs) {
            List<String> toks = splitWords(raw);
            List<String> cur = new ArrayList<>();
            for (String tok : toks) {
                if (measure(paint, tok) <= maxW) {
                    if (!cur.isEmpty()) {
                        List<String> cand = new ArrayList<>(cur);
                        cand.add(tok);
                        if (measure(paint, joinWords(cand)) > maxW) {
                            out.add(joinWords(cur));
                            cur = new ArrayList<>();
                        }
                    }
                    cur.add(tok);
                    continue;
                }
                if (!cur.isEmpty()) {
                    out.add(joinWords(cur));
                    cur = new ArrayList<>();
                }
                int L = tok.codePointCount(0, tok.length());
                boolean done = false;
                if (L >= 6) {
                    for (int k = (L + 1) / 2; k < L - 2; k++) {
                        int bLen = L - k;
                        if (bLen < 3) {
                            break;
                        }
                        String a = tok.substring(0, tok.offsetByCodePoints(0, k));
                        String b = tok.substring(tok.offsetByCodePoints(0, k));
                        if (measure(paint, a) <= maxW && measure(paint, b) <= maxW) {
                            out.add(a);
                            out.add(b);
                            done = true;
                            break;
                        }
                    }
                }
                if (!done) {
                    String e = ellipsize(tok, paint, maxW);
                    if (!e.isEmpty()) {
                        out.add(e);
                    }
                }
            }
            if (!cur.isEmpty()) {
                out.add(joinWords(cur));
            }
        }
        return out.isEmpty() ? null : out;
    }

    private static PlannedText planText(String text, boolean bold, float base, float minStrict,
                                        float softFloor, float maxW, int maxLines, float dp) {
        if (text == null || text.trim().isEmpty() || maxLines <= 0) {
            return null;
        }
        PlannedText best = null;
        for (float s = base; s >= minStrict - 1e-4f; s -= 0.25f) {
            TextPaint p = textPaint(s * dp, 0xFFFFFFFF, bold ? Typeface.BOLD : Typeface.NORMAL);
            List<String> lines = wrapStrict(text, p, maxW);
            if (lines != null && lines.size() <= maxLines) {
                if (best == null || lines.size() < best.lines.size()) {
                    PlannedText pt = new PlannedText();
                    pt.sizeDp = s;
                    pt.lines = lines;
                    pt.paint = p;
                    best = pt;
                }
            }
        }
        if (best != null) {
            return best;
        }
        for (float s = base; s >= softFloor - 1e-4f; s -= 0.25f) {
            TextPaint p = textPaint(s * dp, 0xFFFFFFFF, bold ? Typeface.BOLD : Typeface.NORMAL);
            List<String> lines = wrapSoft(text, p, maxW);
            if (lines != null && lines.size() <= maxLines) {
                PlannedText pt = new PlannedText();
                pt.sizeDp = s;
                pt.lines = lines;
                pt.paint = p;
                return pt;
            }
        }
        return null;
    }

    private static void drawBlockText(Canvas c, RectF rect, ScheduleWidgetProvider.Item item,
                                      float dp, Theme th) {
        float padX = th.blockPadX * dp;
        float padY = th.blockPadY * dp;
        float innerW = (rect.right - rect.left) - padX * 2f;
        float innerH = (rect.bottom - rect.top) - padY * 2f;
        if (innerW < 8f * dp || innerH < 6f * dp) {
            return;
        }
        String name = item.name == null ? "" : item.name;
        String memo = item.memo == null ? "" : item.memo.trim();

        float tbase = th.titleFont;
        float titleLhRatio = 1.18f;
        int maxTitleLines = Math.max(1, (int) Math.floor(innerH / (tbase * dp * titleLhRatio)));
        PlannedText tp = planText(name, true, tbase, th.titleMin, 8.2f, innerW, maxTitleLines, dp);
        float tsize;
        List<String> tlines;
        if (tp == null) {
            tsize = 8.0f;
            TextPaint fp = textPaint(tsize * dp, 0xFFFFFFFF, Typeface.BOLD);
            String e = ellipsize(name, fp, innerW);
            if (e.isEmpty()) {
                e = name.isEmpty() ? "" : name.substring(0, 1);
            }
            tlines = new ArrayList<>();
            tlines.add(e);
            tp = new PlannedText();
            tp.sizeDp = tsize;
            tp.lines = tlines;
            tp.paint = fp;
        } else {
            tsize = tp.sizeDp;
            tlines = tp.lines;
        }
        float tlh = tsize * dp * titleLhRatio;
        float titleH = tlines.size() * tlh;

        float gap = 1.6f * dp;
        List<String> mlines = new ArrayList<>();
        float msize = 0f;
        TextPaint memoPaint = null;
        if (!memo.isEmpty()) {
            float mbase = th.memoFont;
            float memoLhRatio = 1.16f;
            float avail = innerH - titleH - gap;
            int mmax = avail > 0f ? Math.min(3, (int) Math.floor(avail / (mbase * dp * memoLhRatio))) : 0;
            if (mmax >= 1) {
                PlannedText mp = planText(memo, false, mbase, th.memoMin, 7.6f, innerW, mmax, dp);
                if (mp != null) {
                    msize = mp.sizeDp;
                    mlines = mp.lines;
                    memoPaint = mp.paint;
                }
            }
        }
        float mlh = msize * dp * 1.16f;
        float memoH = mlines.size() * mlh;
        float totalH = titleH + (mlines.isEmpty() ? 0f : gap + memoH);
        if (totalH > innerH) {
            mlines = new ArrayList<>();
            memoH = 0f;
            totalH = titleH;
        }

        float y = rect.top + padY + Math.max(0f, (innerH - totalH) / 2f);
        float cx = (rect.left + rect.right) / 2f;

        TextPaint namePaint = tp.paint;
        namePaint.setTextAlign(Paint.Align.CENTER);
        namePaint.setColor(th.titleColor);
        if (memoPaint != null) {
            memoPaint.setTextAlign(Paint.Align.CENTER);
            memoPaint.setColor(th.memoColor);
        }

        c.save();
        c.clipRect(rect.left + 0.5f * dp, rect.top, rect.right - 0.5f * dp, rect.bottom);
        for (String ln : tlines) {
            drawCenteredText(c, ln, cx, y + tlh / 2f, namePaint);
            y += tlh;
        }
        if (!mlines.isEmpty() && memoPaint != null) {
            y += gap;
            for (String ln : mlines) {
                drawCenteredText(c, ln, cx, y + mlh / 2f, memoPaint);
                y += mlh;
            }
        }
        c.restore();
    }

    // ── 빈 시간표 안내 ─────────────────────────────────────────────

    private static void drawEmptyNotice(Canvas c, float gridL, float gridT,
                                        float gridW, float gridH, float dp, Theme th) {
        String title = "등록된 일정이 없습니다";
        String cta = "눌러서 추가";
        float s1 = 12.5f * dp;
        float s2 = 11f * dp;
        Paint p1 = textPaint(s1, th.emptyTitle, Typeface.BOLD);
        p1.setTextAlign(Paint.Align.CENTER);
        Paint p2 = textPaint(s2, th.emptyCta, Typeface.BOLD);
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
        bg.setColor(th.emptyBg);
        bg.setStyle(Paint.Style.FILL);
        float radius = 14f * dp;
        c.drawRoundRect(box, radius, radius, bg);
        Paint border = new Paint(Paint.ANTI_ALIAS_FLAG);
        border.setColor(th.emptyBorder);
        border.setStyle(Paint.Style.STROKE);
        border.setStrokeWidth(Math.max(1f, dp));
        c.drawRoundRect(box, radius, radius, border);

        Paint.FontMetrics fm1 = p1.getFontMetrics();
        float y1 = box.top + padY;
        c.drawText(title, cx, y1 - fm1.ascent, p1);

        Paint.FontMetrics fm2 = p2.getFontMetrics();
        float y2 = y1 + s1 * 1.15f + gap;
        c.drawText(cta, cx, y2 - fm2.ascent, p2);
    }

    // ── 공통 도우미 ────────────────────────────────────────────────

    private static TextPaint textPaint(float sizePx, int color, int style) {
        TextPaint p = new TextPaint(Paint.ANTI_ALIAS_FLAG | Paint.SUBPIXEL_TEXT_FLAG);
        p.setTypeface(Typeface.create("sans-serif", style));
        p.setTextSize(sizePx);
        p.setColor(color);
        return p;
    }
}
