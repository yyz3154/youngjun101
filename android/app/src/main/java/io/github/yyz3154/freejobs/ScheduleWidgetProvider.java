package io.github.yyz3154.freejobs;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.util.Log;
import android.widget.RemoteViews;

import androidx.core.content.FileProvider;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * 홈 화면 위젯 '프리잡스 주간 시간표'.
 *
 * - 웹(assets/index.html)의 window.FreeJobsWidget.syncAllSchedules(JSON)이 넘겨 준
 *   3개 시간표 전체({activeId, timetables:[{id,name,items:[...]}], theme})를 SharedPreferences에 저장하고,
 *   상단 '시간표 1 ⌄' 드롭다운(WidgetPickerActivity)과 주간 격자 시간표(Canvas → Bitmap)로 그린다.
 * - 드롭다운에서 시간표를 고르면 activeId를 바꾸고 위젯을 즉시 다시 그린다.
 * - 오른쪽 ⚙️는 '내 시간표'의 위젯 테마 설정 시트를 바로 열고, ↻는 새로고침한다.
 * - 격자 영역을 누르면 프리잡스 앱의 '내 시간표'가 열린다.
 * - 자정이 지나면 오늘 요일 강조가 바뀌므로 다음 자정에 알람을 걸어 자동으로 갱신한다.
 * - 기존 syncSchedule(JSON)(활성 시간표 배열)도 하위 호환으로 유지한다.
 */
public class ScheduleWidgetProvider extends AppWidgetProvider {

    private static final String TAG = "ScheduleWidget";

    static final String PREFS = "freejobs_widget";
    static final String KEY_SCHEDULE = "schedule_json";       // 하위 호환: 활성 시간표 일정 배열
    static final String KEY_TIMETABLES = "timetables_json";   // 3개 시간표 전체
    static final String KEY_ACTIVE_ID = "active_id";          // 위젯에 보여 줄 시간표 id
    static final String KEY_WEB_ACTIVE_ID = "web_active_id";  // 마지막으로 웹이 보낸 활성 id
    static final String KEY_THEME = "widget_theme";           // white / toss / glass / dark / warm

    static final String ACTION_REFRESH = "io.github.yyz3154.freejobs.action.WIDGET_REFRESH";
    static final String ACTION_MIDNIGHT = "io.github.yyz3154.freejobs.action.WIDGET_MIDNIGHT";
    static final String ACTION_TAB = "io.github.yyz3154.freejobs.action.WIDGET_TAB";
    static final String EXTRA_TAB = "tab_id";

    private static final String[] KO_DAYS = {"월", "화", "수", "목", "금", "토", "일"};

    /** 위젯 레이아웃에서 격자 비트맵이 차지하지 않는 세로 여백(dp): 위아래 패딩 16 + 헤더 36 + 간격 4 */
    private static final int WIDGET_CHROME_HEIGHT_DP = 16 + 36 + 4;
    private static final int WIDGET_CHROME_WIDTH_DP = 16;

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        if (appWidgetIds != null) {
            for (int id : appWidgetIds) {
                try {
                    appWidgetManager.updateAppWidget(id, buildViews(context, id));
                } catch (Exception e) {
                    Log.w(TAG, "onUpdate failed: " + e.getMessage());
                }
            }
        }
        scheduleMidnight(context);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context context, AppWidgetManager appWidgetManager,
                                          int appWidgetId, Bundle newOptions) {
        super.onAppWidgetOptionsChanged(context, appWidgetManager, appWidgetId, newOptions);
        try {
            appWidgetManager.updateAppWidget(appWidgetId, buildViews(context, appWidgetId));
        } catch (Exception e) {
            Log.w(TAG, "optionsChanged failed: " + e.getMessage());
        }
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
    public void onDeleted(Context context, int[] appWidgetIds) {
        super.onDeleted(context, appWidgetIds);
        if (appWidgetIds != null) {
            for (int id : appWidgetIds) {
                cleanupOldGridPngs(context, id, null);
            }
        }
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent != null ? intent.getAction() : null;
        if (ACTION_TAB.equals(action)) {
            String tab = intent.getStringExtra(EXTRA_TAB);
            if (tab != null && !tab.trim().isEmpty()) {
                setActiveId(context, tab.trim());
                refreshAll(context);
            }
            return;
        }
        super.onReceive(context, intent);
        if (ACTION_REFRESH.equals(action) || ACTION_MIDNIGHT.equals(action)) {
            refreshAll(context);
        }
    }

    /** 저장된 시간표로 모든 홈 화면 위젯을 다시 그리고 다음 자정 알람도 다시 건다. */
    public static void refreshAll(Context context) {
        try {
            AppWidgetManager manager = AppWidgetManager.getInstance(context);
            int[] ids = manager.getAppWidgetIds(new ComponentName(context, ScheduleWidgetProvider.class));
            if (ids != null && ids.length > 0) {
                for (int id : ids) {
                    manager.updateAppWidget(id, buildViews(context, id));
                }
                scheduleMidnight(context);
            }
        } catch (Exception e) {
            Log.w(TAG, "refreshAll failed: " + e.getMessage());
        }
    }

    // ── 저장소 ─────────────────────────────────────────────────────

    /** 하위 호환: 웹의 syncSchedule(JSON)이 넘긴 활성 시간표 일정 배열을 저장한다. */
    static void saveSchedule(Context context, String json) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        prefs.edit().putString(KEY_SCHEDULE, json == null ? "[]" : json).apply();
    }

    static String loadSchedule(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        return prefs.getString(KEY_SCHEDULE, "[]");
    }

    /**
     * 웹의 syncAllSchedules(JSON)이 넘긴 3개 시간표 전체를 저장한다.
     * JSON: {activeId:"1", timetables:[{id:"1", name:"시간표 1", items:[...]}, ...], theme:"white"}
     */
    static void saveAllSchedules(Context context, String json) {
        if (json == null) {
            return;
        }
        String activeId;
        String theme;
        try {
            JSONObject root = new JSONObject(json);
            if (root.optJSONArray("timetables") == null) {
                Log.w(TAG, "saveAllSchedules: timetables 없음");
                return;
            }
            activeId = root.optString("activeId", "").trim();
            theme = root.optString("theme", "").trim();
        } catch (Exception e) {
            Log.w(TAG, "saveAllSchedules invalid json: " + e.getMessage());
            return;
        }
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        SharedPreferences.Editor ed = prefs.edit();
        ed.putString(KEY_TIMETABLES, json);
        if (!theme.isEmpty()) {
            ed.putString(KEY_THEME, WidgetGridRenderer.normalizeTheme(theme));
        }
        String prevWebActive = prefs.getString(KEY_WEB_ACTIVE_ID, null);
        String curActive = prefs.getString(KEY_ACTIVE_ID, null);
        boolean webChangedActive = prevWebActive == null || !prevWebActive.equals(activeId);
        // 웹에서 활성 탭을 바꾼 경우에만 위젯의 활성 탭을 따라 바꾼다.
        // 위젯 상단에서 사용자가 고른 탭은 웹의 활성 탭이 그대로인 동안 유지한다.
        if (!activeId.isEmpty() && (curActive == null || webChangedActive)) {
            ed.putString(KEY_ACTIVE_ID, activeId);
        }
        if (!activeId.isEmpty()) {
            ed.putString(KEY_WEB_ACTIVE_ID, activeId);
        }
        ed.apply();
    }

    static void setActiveId(Context context, String id) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        prefs.edit().putString(KEY_ACTIVE_ID, id).apply();
    }

    // ── 시간표 데이터 ──────────────────────────────────────────────

    static class Item {
        String id = "";
        String name = "";
        String cat = "school";
        String start = "";
        String end = "";
        String memo = "";
        String color = "";
        boolean[] days = new boolean[7];
    }

    static class Timetable {
        String id = "1";
        String name = "시간표 1";
        List<Item> items = new ArrayList<>();
    }

    static class WidgetData {
        String activeId = "1";
        String theme = WidgetGridRenderer.THEME_WHITE;
        List<Timetable> timetables = new ArrayList<>();

        Timetable active() {
            for (Timetable t : timetables) {
                if (t.id.equals(activeId)) {
                    return t;
                }
            }
            return timetables.isEmpty() ? new Timetable() : timetables.get(0);
        }
    }

    /** java.util.Calendar 요일(일=1..토=7) → 웹 시간표 인덱스(월=0..일=6). */
    static int dayIndex(Calendar cal) {
        return (cal.get(Calendar.DAY_OF_WEEK) + 5) % 7;
    }

    static WidgetData loadData(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        WidgetData data = new WidgetData();
        data.theme = WidgetGridRenderer.normalizeTheme(prefs.getString(KEY_THEME, null));
        String tj = prefs.getString(KEY_TIMETABLES, null);
        if (tj != null && !tj.trim().isEmpty()) {
            try {
                JSONObject root = new JSONObject(tj);
                data.activeId = root.optString("activeId", "1").trim();
                String rootTheme = root.optString("theme", "").trim();
                if (!rootTheme.isEmpty()) {
                    data.theme = WidgetGridRenderer.normalizeTheme(rootTheme);
                }
                JSONArray arr = root.optJSONArray("timetables");
                if (arr != null) {
                    for (int i = 0; i < arr.length(); i++) {
                        JSONObject o = arr.optJSONObject(i);
                        if (o == null) {
                            continue;
                        }
                        Timetable t = new Timetable();
                        t.id = o.optString("id", String.valueOf(i + 1)).trim();
                        if (t.id.isEmpty()) {
                            t.id = String.valueOf(i + 1);
                        }
                        String nm = o.optString("name", "").trim();
                        t.name = nm.isEmpty() ? ("시간표 " + t.id) : nm;
                        t.items = parseItems(o.optJSONArray("items"));
                        data.timetables.add(t);
                    }
                }
            } catch (Exception e) {
                Log.w(TAG, "loadData parse failed: " + e.getMessage());
                data.timetables.clear();
            }
        }
        if (data.timetables.isEmpty()) {
            Timetable t = new Timetable();
            t.id = "1";
            t.name = "시간표 1";
            t.items = parseItems(loadSchedule(context));
            data.timetables.add(t);
        }

        // 1·2·3 세 슬롯을 항상 채운다(없는 슬롯은 빈 기본 시간표).
        List<Timetable> fixed = new ArrayList<>();
        for (int id = 1; id <= 3; id++) {
            String sid = String.valueOf(id);
            Timetable found = null;
            for (Timetable t : data.timetables) {
                if (sid.equals(t.id)) {
                    found = t;
                    break;
                }
            }
            if (found == null) {
                found = new Timetable();
                found.id = sid;
                found.name = "시간표 " + sid;
            }
            fixed.add(found);
        }
        data.timetables = fixed;

        String storedActive = prefs.getString(KEY_ACTIVE_ID, null);
        if (storedActive != null && !storedActive.trim().isEmpty()) {
            data.activeId = storedActive.trim();
        }
        boolean exists = false;
        for (Timetable t : data.timetables) {
            if (t.id.equals(data.activeId)) {
                exists = true;
                break;
            }
        }
        if (!exists) {
            data.activeId = data.timetables.get(0).id;
        }
        return data;
    }

    /** 하위 호환용: 활성 시간표에서 오늘 요일 일정만 골라 낸다. */
    static List<Item> todaysItems(Context context, int todayIdx) {
        List<Item> all = loadData(context).active().items;
        List<Item> today = new ArrayList<>();
        for (Item it : all) {
            if (todayIdx >= 0 && todayIdx < 7 && it.days[todayIdx]) {
                today.add(it);
            }
        }
        return today;
    }

    static List<Item> parseItems(String json) {
        if (json == null || json.trim().isEmpty()) {
            return new ArrayList<>();
        }
        try {
            return parseItems(new JSONArray(json));
        } catch (Exception e) {
            Log.w(TAG, "parseItems failed: " + e.getMessage());
            return new ArrayList<>();
        }
    }

    static List<Item> parseItems(JSONArray arr) {
        List<Item> out = new ArrayList<>();
        if (arr == null) {
            return out;
        }
        for (int i = 0; i < arr.length(); i++) {
            JSONObject o = arr.optJSONObject(i);
            if (o == null) {
                continue;
            }
            Item it = new Item();
            it.id = o.optString("id", "").trim();
            it.name = o.optString("name", "").trim();
            if (it.name.isEmpty()) {
                continue;
            }
            String cat = o.optString("cat", "school").trim();
            it.cat = ("lesson".equals(cat) || "club".equals(cat) || "health".equals(cat))
                    ? cat : "school";
            it.start = normalizeTime(o.optString("start", ""), "14:00");
            it.end = normalizeTime(o.optString("end", ""), "15:00");
            if (toMinutes(it.end) <= toMinutes(it.start)) {
                it.end = normalizeTime(addMinutes(it.start, 60), "15:00");
            }
            it.memo = o.optString("memo", "").trim();
            it.color = o.optString("color", "").trim();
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

    static int toMinutes(String time) {
        String s = normalizeTime(time, "00:00");
        try {
            int h = Integer.parseInt(s.substring(0, 2));
            int m = Integer.parseInt(s.substring(3, 5));
            return h * 60 + m;
        } catch (Exception e) {
            return 0;
        }
    }

    private static String addMinutes(String hhmm, int add) {
        int total = Math.max(0, Math.min(23 * 60 + 59, toMinutes(hhmm) + add));
        return String.format(Locale.US, "%02d:%02d", total / 60, total % 60);
    }

    // ── 위젯 화면 그리기 ────────────────────────────────────────────

    static RemoteViews buildViews(Context context, int appWidgetId) {
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_schedule);
        WidgetData data = loadData(context);
        Timetable active = data.active();
        String theme = WidgetGridRenderer.normalizeTheme(data.theme);

        // 테마별 카드 배경·드롭다운·아이콘 색상
        views.setInt(R.id.widgetRoot, "setBackgroundResource", WidgetGridRenderer.cardBgRes(theme));
        views.setTextViewText(R.id.widgetTimetableLabel, active.name);
        views.setContentDescription(R.id.widgetTimetablePicker, active.name + " 선택, 시간표 바꾸기");
        views.setInt(R.id.widgetTimetablePicker, "setBackgroundResource",
                WidgetGridRenderer.dropdownBgRes(theme));
        views.setTextColor(R.id.widgetTimetableLabel, WidgetGridRenderer.dropdownTextColor(theme));
        views.setImageViewResource(R.id.widgetSettings, WidgetGridRenderer.settingsIconRes(theme));
        views.setImageViewResource(R.id.widgetRefresh, WidgetGridRenderer.refreshIconRes(theme));

        // 왼쪽 위 '시간표 1 ⌄' 드롭다운 → 경량 선택 다이얼로그
        Intent picker = new Intent(context, WidgetPickerActivity.class);
        picker.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pickerPi = PendingIntent.getActivity(context, 4, picker,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.widgetTimetablePicker, pickerPi);

        // 오른쪽 위 ⚙️ → 앱의 '내 시간표' + 위젯 설정 시트
        Intent settings = new Intent(context, MainActivity.class);
        settings.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP
                | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        settings.putExtra(MainActivity.EXTRA_OPEN_VIEW, MainActivity.OPEN_VIEW_SCHEDULE_SETTINGS);
        PendingIntent settingsPi = PendingIntent.getActivity(context, 3, settings,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.widgetSettings, settingsPi);

        // 새로고침(↻)
        Intent refresh = new Intent(context, ScheduleWidgetProvider.class);
        refresh.setAction(ACTION_REFRESH);
        PendingIntent refreshPi = PendingIntent.getBroadcast(context, 1, refresh,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.widgetRefresh, refreshPi);

        // 주간 격자 시간표 비트맵 (v11 1.0.10)
        // v10까지는 RemoteViews 비트맵 850KB(Binder TransactionTooLarge) 상한 때문에
        // 격자를 640px·400×530px 수준으로 축소해 그려서 홈 화면에서 흐릿했다.
        // 이제는 기기 density 그대로의 풀해상도 PNG를 캐시 폴더에 저장하고 FileProvider URI로 넘긴다.
        // (메모리 안전 상한 MAX_FILE_BITMAP_SIDE만 둔다 — 850KB Binder 축소 없음)
        final int MAX_FILE_BITMAP_SIDE = 1600;
        int[] sizeDp = widgetGridSizeDp(context, appWidgetId);
        float density = context.getResources().getDisplayMetrics().density;
        int wPx = Math.max(1, Math.round(sizeDp[0] * density));
        int hPx = Math.max(1, Math.round(sizeDp[1] * density));
        float effDensity = density;
        int longest = Math.max(wPx, hPx);
        if (longest > MAX_FILE_BITMAP_SIDE) {
            float scale = (float) MAX_FILE_BITMAP_SIDE / (float) longest;
            wPx = Math.max(1, Math.round(wPx * scale));
            hPx = Math.max(1, Math.round(hPx * scale));
            effDensity = density * scale;
        }
        Calendar now = Calendar.getInstance();
        int todayIdx = dayIndex(now);
        String todayLabel = todayBadgeText(now);
        try {
            Bitmap bmp = WidgetGridRenderer.render(active.items, wPx, hPx, effDensity,
                    todayIdx, theme, todayLabel);
            if (bmp != null) {
                boolean delivered = false;
                try {
                    // 매번 새 파일명(grid_<id>_<ts>.png)이라 런처가 옛 URI 캐시를 재사용하지 않는다.
                    File outFile = saveGridPng(context, appWidgetId, bmp);
                    Uri uri = FileProvider.getUriForFile(context,
                            context.getPackageName() + ".widgetfileprovider", outFile);
                    grantUriToLaunchers(context, uri);
                    views.setImageViewUri(R.id.widgetGrid, uri);
                    delivered = true;
                } catch (Throwable t) {
                    Log.w(TAG, "FileProvider grid delivery failed, fallback bitmap: " + t);
                }
                if (!delivered) {
                    // 파일 저장·FileProvider URI 생성 실패 시: 850KB 이하로 줄인 비트맵으로 안전하게 표시
                    setFallbackBitmap(views, bmp);
                }
            }
        } catch (Throwable t) {
            // 렌더 실패 시에도 헤더·클릭이 살아 있는 유효한 RemoteViews를 그대로 돌려준다.
            Log.w(TAG, "grid render failed: " + t);
        }
        views.setContentDescription(R.id.widgetGrid, active.name + " 주간 시간표");

        // 격자 영역을 누르면 앱의 '내 시간표' 열기
        Intent open = new Intent(context, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP
                | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        open.putExtra(MainActivity.EXTRA_OPEN_VIEW, MainActivity.OPEN_VIEW_SCHEDULE);
        PendingIntent openPi = PendingIntent.getActivity(context, 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        views.setOnClickPendingIntent(R.id.widgetGrid, openPi);
        return views;
    }

    /**
     * 격자 PNG를 cacheDir/widget_grid/grid_<appWidgetId>_<ts>.png 로 저장한다.
     * 매번 새 이름을 써서 One UI Home 등 런처의 같은 URI 캐시가 옛 시간표를 보여 주지 않게 하고,
     * 같은 위젯의 이전 grid_<id>_*.png 파일들은 지워 캐시가 쌓이지 않게 한다.
     */
    private static File saveGridPng(Context context, int appWidgetId, Bitmap bmp) throws Exception {
        File dir = new File(context.getCacheDir(), "widget_grid");
        if (!dir.exists() && !dir.mkdirs()) {
            throw new IllegalStateException("widget_grid cache dir create failed");
        }
        long ts = System.currentTimeMillis();
        File out = new File(dir, "grid_" + appWidgetId + "_" + ts + ".png");
        while (out.exists()) {
            ts++;
            out = new File(dir, "grid_" + appWidgetId + "_" + ts + ".png");
        }
        FileOutputStream fos = null;
        boolean ok = false;
        try {
            fos = new FileOutputStream(out);
            ok = bmp.compress(Bitmap.CompressFormat.PNG, 100, fos);
            fos.flush();
        } finally {
            if (fos != null) {
                try {
                    fos.close();
                } catch (Exception ignored) {
                    // 닫기 실패는 무시
                }
            }
            if (!ok && out.exists()) {
                //noinspection ResultOfMethodCallIgnored
                out.delete();
            }
        }
        if (!ok) {
            throw new IllegalStateException("PNG compress failed");
        }
        cleanupOldGridPngs(context, appWidgetId, out.getName());
        return out;
    }

    /** 같은 위젯의 이전 grid_<id>_*.png 파일 중 keepName을 뺀 나머지를 지운다. */
    private static void cleanupOldGridPngs(Context context, int appWidgetId, String keepName) {
        try {
            File dir = new File(context.getCacheDir(), "widget_grid");
            File[] files = dir.listFiles();
            if (files == null) {
                return;
            }
            String prefix = "grid_" + appWidgetId + "_";
            for (File f : files) {
                if (f == null || !f.isFile()) {
                    continue;
                }
                String n = f.getName();
                if (keepName != null && n.equals(keepName)) {
                    continue;
                }
                if (n.startsWith(prefix) && n.endsWith(".png")) {
                    //noinspection ResultOfMethodCallIgnored
                    f.delete();
                }
            }
        } catch (Exception e) {
            Log.w(TAG, "cleanupOldGridPngs failed: " + e.getMessage());
        }
    }

    /** 모든 홈 런처 + 삼성 런처 + 시스템UI에 격자 PNG URI 읽기 권한을 부여한다. */
    private static void grantUriToLaunchers(Context context, Uri uri) {
        Set<String> packages = new LinkedHashSet<>();
        try {
            Intent home = new Intent(Intent.ACTION_MAIN);
            home.addCategory(Intent.CATEGORY_HOME);
            List<ResolveInfo> launchers = context.getPackageManager()
                    .queryIntentActivities(home, 0);
            if (launchers != null) {
                for (ResolveInfo ri : launchers) {
                    if (ri != null && ri.activityInfo != null
                            && ri.activityInfo.packageName != null
                            && !ri.activityInfo.packageName.isEmpty()) {
                        packages.add(ri.activityInfo.packageName);
                    }
                }
            }
        } catch (Exception e) {
            Log.w(TAG, "launcher query failed: " + e.getMessage());
        }
        packages.add("com.sec.android.app.launcher");
        packages.add("com.android.systemui");
        for (String pkg : packages) {
            try {
                context.grantUriPermission(pkg, uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (Exception e) {
                Log.w(TAG, "grantUriPermission failed for " + pkg + ": " + e.getMessage());
            }
        }
    }

    /** FileProvider 전달 실패 시 안전한 fallback: ARGB_8888 850KB 이하로 줄여 setImageViewBitmap. */
    private static void setFallbackBitmap(RemoteViews views, Bitmap bmp) {
        try {
            final long MAX_BITMAP_BYTES = 850_000L;
            int w = bmp.getWidth();
            int h = bmp.getHeight();
            long bytes = (long) w * (long) h * 4L;
            Bitmap out = bmp;
            if (bytes > MAX_BITMAP_BYTES) {
                float scale = (float) Math.sqrt((double) MAX_BITMAP_BYTES / (double) bytes);
                int nw = Math.max(1, (int) Math.floor(w * scale));
                int nh = Math.max(1, (int) Math.floor(h * scale));
                out = Bitmap.createScaledBitmap(bmp, nw, nh, true);
            }
            views.setImageViewBitmap(R.id.widgetGrid, out);
        } catch (Throwable t) {
            Log.w(TAG, "fallback bitmap failed: " + t);
        }
    }

    /** 오늘 날짜 뱃지 문구: 예) 12.18 금 */
    static String todayBadgeText(Calendar cal) {
        int month = cal.get(Calendar.MONTH) + 1;
        int day = cal.get(Calendar.DAY_OF_MONTH);
        int idx = dayIndex(cal);
        return month + "." + day + " " + KO_DAYS[idx];
    }

    /** 위젯 크기(dp)에서 격자 ImageView가 차지할 크기(dp)를 구한다. */
    static int[] widgetGridSizeDp(Context context, int appWidgetId) {
        int wDp = 0;
        int hDp = 0;
        try {
            AppWidgetManager manager = AppWidgetManager.getInstance(context);
            Bundle opts = manager.getAppWidgetOptions(appWidgetId);
            if (opts != null) {
                int minW = opts.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 0);
                int minH = opts.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, 0);
                int maxW = opts.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH, 0);
                int maxH = opts.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 0);
                wDp = minW > 0 ? minW : maxW;
                hDp = minH > 0 ? minH : maxH;
            }
        } catch (Exception e) {
            Log.w(TAG, "widgetGridSizeDp failed: " + e.getMessage());
        }
        if (wDp <= 0) {
            wDp = 320;
        }
        if (hDp <= 0) {
            hDp = 300;
        }
        int gridW = Math.max(80, wDp - WIDGET_CHROME_WIDTH_DP);
        int gridH = Math.max(80, hDp - WIDGET_CHROME_HEIGHT_DP);
        return new int[]{gridW, gridH};
    }

    // ── 자정 갱신 알람 ─────────────────────────────────────────────

    private static PendingIntent midnightIntent(Context context) {
        Intent intent = new Intent(context, ScheduleWidgetProvider.class);
        intent.setAction(ACTION_MIDNIGHT);
        return PendingIntent.getBroadcast(context, 2, intent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    /** 다음 자정(00:00:05)에 오늘 요일 강조가 바뀌도록 알람을 건다. */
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
