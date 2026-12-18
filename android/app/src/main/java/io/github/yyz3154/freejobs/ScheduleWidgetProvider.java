package io.github.yyz3154.freejobs;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.util.Log;
import android.view.View;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;

/**
 * 홈 화면 위젯 '프리잡스 오늘 시간표'.
 *
 * - 웹(assets/index.html)의 window.FreeJobsWidget.syncSchedule(JSON)이 넘겨 준 시간표
 *   (localStorage fj_sched_item_* 를 모은 것과 같은 형식: {id,name,cat,days[월=0..일=6],start,end,memo})
 *   를 SharedPreferences에 저장하고, 오늘 요일 일정을 시간순으로 최대 4건 보여 준다.
 * - 위젯을 누르면 프리잡스 앱이 열리고, 새로고침(↻)을 누르면 오늘 요일 기준으로 다시 그린다.
 * - 자정이 지나면 요일이 바뀌므로 다음 자정에 알람을 걸어 자동으로 갱신한다.
 */
public class ScheduleWidgetProvider extends AppWidgetProvider {

    private static final String TAG = "ScheduleWidget";

    static final String PREFS = "freejobs_widget";
    static final String KEY_SCHEDULE = "schedule_json";

    static final String ACTION_REFRESH = "io.github.yyz3154.freejobs.action.WIDGET_REFRESH";
    static final String ACTION_MIDNIGHT = "io.github.yyz3154.freejobs.action.WIDGET_MIDNIGHT";

    private static final String[] KO_DAYS = {"월", "화", "수", "목", "금", "토", "일"};
    private static final int MAX_ROWS = 4; // 4×2 기본 크기에 맞춘 최대 표시 건수 (건수는 헤더에 전체 표시)

    private static final int[] ROW_ID = {
            R.id.widget_row_1, R.id.widget_row_2, R.id.widget_row_3, R.id.widget_row_4
    };
    private static final int[] MAIN_ID = {
            R.id.widget_main_1, R.id.widget_main_2, R.id.widget_main_3, R.id.widget_main_4
    };
    private static final int[] MEMO_ID = {
            R.id.widget_memo_1, R.id.widget_memo_2, R.id.widget_memo_3, R.id.widget_memo_4
    };

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        if (appWidgetIds != null) {
            RemoteViews views = buildViews(context);
            for (int id : appWidgetIds) {
                appWidgetManager.updateAppWidget(id, views);
            }
        }
        scheduleMidnight(context);
    }

    @Override
    public void onEnabled(Context context) {
        super.onEnabled(context);
        scheduleMidnight(context);
    }

    @Override
    public void onDisabled(Context context) {
        super.onDisabled(context);
        AlarmManager am = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
        if (am != null) {
            am.cancel(midnightIntent(context));
        }
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        super.onReceive(context, intent);
        String action = intent != null ? intent.getAction() : null;
        if (ACTION_REFRESH.equals(action) || ACTION_MIDNIGHT.equals(action)) {
            refreshAll(context);
        }
    }

    /** 저장된 시간표로 모든 홈 화면 위젯을 지금 요일 기준으로 다시 그리고 다음 자정 알람도 다시 건다. */
    public static void refreshAll(Context context) {
        try {
            AppWidgetManager manager = AppWidgetManager.getInstance(context);
            int[] ids = manager.getAppWidgetIds(new ComponentName(context, ScheduleWidgetProvider.class));
            if (ids != null && ids.length > 0) {
                RemoteViews views = buildViews(context);
                for (int id : ids) {
                    manager.updateAppWidget(id, views);
                }
                scheduleMidnight(context);
            }
        } catch (Exception e) {
            Log.w(TAG, "refreshAll failed: " + e.getMessage());
        }
    }

    /** 웹의 syncSchedule(JSON)이 넘긴 시간표 JSON을 저장한다. */
    static void saveSchedule(Context context, String json) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        prefs.edit().putString(KEY_SCHEDULE, json == null ? "[]" : json).apply();
    }

    static String loadSchedule(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        return prefs.getString(KEY_SCHEDULE, "[]");
    }

    // ── 위젯 화면 그리기 ────────────────────────────────────────────

    static RemoteViews buildViews(Context context) {
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_schedule);

        Calendar cal = Calendar.getInstance();
        int todayIdx = dayIndex(cal); // 월=0 .. 일=6
        List<Item> today = todaysItems(context, todayIdx);

        views.setTextViewText(R.id.widgetTitle, "오늘(" + KO_DAYS[todayIdx] + ") 시간표");
        views.setTextViewText(R.id.widgetCount, today.size() + "건");

        // 위젯 전체를 누르면 프리잡스 앱 열기
        Intent open = new Intent(context, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP
                | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent openPi = PendingIntent.getActivity(context, 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.widgetRoot, openPi);

        // 새로고침(↻): 오늘 요일 기준으로 다시 그리기
        Intent refresh = new Intent(context, ScheduleWidgetProvider.class);
        refresh.setAction(ACTION_REFRESH);
        PendingIntent refreshPi = PendingIntent.getBroadcast(context, 1, refresh,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.widgetRefresh, refreshPi);

        views.setViewVisibility(R.id.widgetEmpty, today.isEmpty() ? View.VISIBLE : View.GONE);

        for (int i = 0; i < MAX_ROWS; i++) {
            if (i < today.size()) {
                Item it = today.get(i);
                views.setViewVisibility(ROW_ID[i], View.VISIBLE);
                views.setTextViewText(MAIN_ID[i], it.start + "–" + it.end + " · " + it.name);
                if (it.memo != null && !it.memo.isEmpty()) {
                    views.setViewVisibility(MEMO_ID[i], View.VISIBLE);
                    views.setTextViewText(MEMO_ID[i], it.memo);
                } else {
                    views.setViewVisibility(MEMO_ID[i], View.GONE);
                }
            } else {
                views.setViewVisibility(ROW_ID[i], View.GONE);
            }
        }
        return views;
    }

    // ── 시간표 데이터 ──────────────────────────────────────────────

    static class Item {
        String name = "";
        String start = "";
        String end = "";
        String memo = "";
        boolean[] days = new boolean[7];
    }

    /** java.util.Calendar 요일(일=1..토=7) → 웹 시간표 인덱스(월=0..일=6). */
    static int dayIndex(Calendar cal) {
        return (cal.get(Calendar.DAY_OF_WEEK) + 5) % 7;
    }

    static List<Item> todaysItems(Context context, int todayIdx) {
        List<Item> all = parseItems(loadSchedule(context));
        List<Item> today = new ArrayList<>();
        for (Item it : all) {
            if (todayIdx >= 0 && todayIdx < 7 && it.days[todayIdx]) {
                today.add(it);
            }
        }
        return today;
    }

    static List<Item> parseItems(String json) {
        List<Item> out = new ArrayList<>();
        if (json == null || json.trim().isEmpty()) {
            return out;
        }
        try {
            JSONArray arr = new JSONArray(json);
            for (int i = 0; i < arr.length(); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o == null) {
                    continue;
                }
                Item it = new Item();
                it.name = o.optString("name", "").trim();
                if (it.name.isEmpty()) {
                    continue;
                }
                it.start = normalizeTime(o.optString("start", ""), "14:00");
                it.end = normalizeTime(o.optString("end", ""), "15:00");
                it.memo = o.optString("memo", "").trim();
                JSONArray d = o.optJSONArray("days");
                if (d != null) {
                    for (int j = 0; j < d.length(); j++) {
                        int di = d.optInt(j, -1);
                        if (di >= 0 && di <= 6) {
                            it.days[di] = true;
                        }
                    }
                }
                out.add(it);
            }
        } catch (Exception e) {
            Log.w(TAG, "parseItems failed: " + e.getMessage());
            return new ArrayList<>();
        }
        Collections.sort(out, new Comparator<Item>() {
            @Override
            public int compare(Item a, Item b) {
                int c = a.start.compareTo(b.start);
                return c != 0 ? c : a.name.compareTo(b.name);
            }
        });
        return out;
    }

    static String normalizeTime(String raw, String fallback) {
        String t = raw == null ? "" : raw.trim();
        String[] p = t.split(":");
        if (p.length >= 2) {
            try {
                int h = Integer.parseInt(p[0].trim());
                int m = Integer.parseInt(p[1].trim());
                if (h >= 0 && h <= 23 && m >= 0 && m <= 59) {
                    return String.format(Locale.US, "%02d:%02d", h, m);
                }
            } catch (NumberFormatException ignored) {
                // 아래 fallback 사용
            }
        }
        return fallback;
    }

    // ── 자정 갱신 알람 ─────────────────────────────────────────────

    private static PendingIntent midnightIntent(Context context) {
        Intent intent = new Intent(context, ScheduleWidgetProvider.class);
        intent.setAction(ACTION_MIDNIGHT);
        return PendingIntent.getBroadcast(context, 2, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    /** 다음 자정(00:00:05)에 요일이 바뀐 것을 반영하도록 알람을 건다. */
    static void scheduleMidnight(Context context) {
        try {
            AlarmManager am = (AlarmManager) context.getSystemService(Context.ALARM_SERVICE);
            if (am == null) {
                return;
            }
            Calendar next = Calendar.getInstance();
            next.add(Calendar.DAY_OF_YEAR, 1);
            next.set(Calendar.HOUR_OF_DAY, 0);
            next.set(Calendar.MINUTE, 0);
            next.set(Calendar.SECOND, 5);
            next.set(Calendar.MILLISECOND, 0);
            PendingIntent pi = midnightIntent(context);
            try {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next.getTimeInMillis(), pi);
            } catch (Exception e) {
                am.set(AlarmManager.RTC_WAKEUP, next.getTimeInMillis(), pi);
            }
        } catch (Exception e) {
            Log.w(TAG, "scheduleMidnight failed: " + e.getMessage());
        }
    }
}
