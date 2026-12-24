package io.github.yyz3154.freejobs;

import android.Manifest;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.util.Log;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * v1.0.15: 관심 지역 새 공고 알림 공용 도우미.
 * - 웹(tax/index.html)이 FreeJobsAndroid 브리지로 넘긴 상태(켜짐/지역/알림함/기준선)를 SharedPreferences 에 보관
 * - WorkManager(JobAlertWorker)를 켜고 끄기
 * - 알림 문구(지역 요약 + 건수) 만들기, 시스템 알림 띄우기
 * 문구 규칙·지역 매칭은 tax/index.html 의 fjAlertRegionSummary / jobMatchesRegion 과 같다.
 */
final class JobAlert {

    private static final String TAG = "FreeJobs";

    static final String PREFS = "fj_alert_prefs";
    static final String WORK_NAME = "fj_job_alert_periodic";
    static final String CHANNEL_ID = "fj_region_alerts";
    static final int NOTIFICATION_ID = 7315;
    static final String REMOTE_JOBS_URL = "https://yyz3154.github.io/youngjun101/tax/jobs.json";
    static final int MAX_ALERTS = 30;
    static final int DAILY_CAP = 3;

    /** 공고 업데이트(08:30·12:30·18:30) 뒤 살짝 지나 확인한다 — 배포가 아직 안 끝났을 수 있어서 */
    private static final int[][] SLOTS = {{18, 35}, {12, 35}, {8, 35}};

    private static final TimeZone KST = TimeZone.getTimeZone("Asia/Seoul");

    private static final String[] KNOWN_REGIONS = {
            "서울", "경기", "인천", "부산", "대구", "광주", "대전", "울산", "세종",
            "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"
    };

    private static final Pattern P_FULL = Pattern.compile("(\\d{4})\\s*[-/.년]\\s*(\\d{1,2})\\s*[-/.월]\\s*(\\d{1,2})");
    private static final Pattern P_TIME = Pattern.compile("(\\d{1,2})\\s*[:시]\\s*(\\d{1,2})");
    private static final Pattern P_MD = Pattern.compile("(\\d{1,2})\\s*[-/.월]\\s*(\\d{1,2})\\s*일?");
    private static final Pattern P_ALWAYS = Pattern.compile("상시|채용시|수시|미정|기한\\s*없|무기한");

    private JobAlert() {
    }

    static SharedPreferences prefs(Context ctx) {
        return ctx.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    // ── 웹 ↔ 네이티브 상태 ───────────────────────────────────────────────

    /** 웹이 넘긴 전체 상태(켜짐·지역·알림함·읽지 않음·기준선)를 저장한다. 반환값: 알림 켜짐 여부 */
    static boolean applyState(Context ctx, String json) {
        boolean on = false;
        try {
            JSONObject o = new JSONObject(json == null || json.trim().isEmpty() ? "{}" : json);
            on = o.optBoolean("on", false);
            JSONArray regions = o.optJSONArray("regions");
            JSONArray alerts = o.optJSONArray("alerts");
            JSONArray ids = o.optJSONArray("seenIds");
            int unread = o.optInt("unread", 0);

            SharedPreferences.Editor ed = prefs(ctx).edit();
            ed.putBoolean("on", on);
            ed.putString("regions", regions == null ? "[]" : regions.toString());
            ed.putString("alerts", alerts == null ? "[]" : alerts.toString());
            ed.putInt("unread", unread);
            ed.putString("seen_updated_at", o.optString("seenUpdatedAt", ""));
            if (ids != null) {
                ed.putString("seen_ids", ids.toString());
            }
            ed.apply();

            syncSchedule(ctx, on);
            if (unread <= 0) {
                cancelNotification(ctx);
            }
        } catch (Exception e) {
            Log.w(TAG, "alert applyState: " + e.getMessage());
        }
        return on;
    }

    /** 켜짐/지역만 저장하고 백그라운드 확인(WorkManager)을 켜고 끈다. 반환값: 알림 켜짐 여부 */
    static boolean applyConfig(Context ctx, boolean enabled, String regionsJson) {
        try {
            JSONArray regions;
            try {
                regions = new JSONArray(regionsJson == null ? "[]" : regionsJson);
            } catch (Exception e) {
                regions = new JSONArray();
            }
            prefs(ctx).edit()
                    .putBoolean("on", enabled)
                    .putString("regions", regions.toString())
                    .apply();
            syncSchedule(ctx, enabled);
        } catch (Exception e) {
            Log.w(TAG, "alert applyConfig: " + e.getMessage());
        }
        return enabled;
    }

    /** 웹이 읽을 현재 상태 JSON 문자열 */
    static String readState(Context ctx) {
        SharedPreferences sp = prefs(ctx);
        try {
            JSONObject o = new JSONObject();
            o.put("on", sp.getBoolean("on", false));
            o.put("regions", new JSONArray(sp.getString("regions", "[]")));
            o.put("alerts", new JSONArray(sp.getString("alerts", "[]")));
            o.put("unread", sp.getInt("unread", 0));
            o.put("seenUpdatedAt", sp.getString("seen_updated_at", ""));
            o.put("seenIds", new JSONArray(sp.getString("seen_ids", "[]")));
            return o.toString();
        } catch (Exception e) {
            return "{}";
        }
    }

    static boolean notificationsAllowed(Context ctx) {
        try {
            return NotificationManagerCompat.from(ctx).areNotificationsEnabled();
        } catch (Exception e) {
            return false;
        }
    }

    /** 알림이 켜져 있을 때만 15분 주기 WorkManager 를 등록한다(실제 네트워크 확인은 업데이트 회차당 1번). */
    static void syncSchedule(Context ctx, boolean enabled) {
        try {
            WorkManager wm = WorkManager.getInstance(ctx.getApplicationContext());
            if (enabled) {
                Constraints c = new Constraints.Builder()
                        .setRequiredNetworkType(NetworkType.CONNECTED)
                        .build();
                PeriodicWorkRequest req = new PeriodicWorkRequest.Builder(
                        JobAlertWorker.class, 15, TimeUnit.MINUTES)
                        .setConstraints(c)
                        .build();
                wm.enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, req);
            } else {
                wm.cancelUniqueWork(WORK_NAME);
            }
        } catch (Exception e) {
            // WorkManager 초기화 문제 등으로 앱이 죽지 않게만 한다 (웹 안 알림함은 그대로 동작)
            Log.w(TAG, "alert schedule: " + e.getMessage());
        }
    }

    // ── 시간 계산 (한국 시간 기준) ────────────────────────────────────────

    /** 지금이 어느 업데이트 회차(08:35·12:35·18:35) 뒤인지. 08:35 이전이면 null. */
    static String currentSlotKey(long now) {
        Calendar c = Calendar.getInstance(KST);
        c.setTimeInMillis(now);
        int y = c.get(Calendar.YEAR);
        int mo = c.get(Calendar.MONTH) + 1;
        int d = c.get(Calendar.DAY_OF_MONTH);
        int mins = c.get(Calendar.HOUR_OF_DAY) * 60 + c.get(Calendar.MINUTE);
        for (int[] slot : SLOTS) {
            if (mins >= slot[0] * 60 + slot[1]) {
                return String.format(Locale.US, "%04d-%02d-%02d %02d:%02d", y, mo, d, slot[0], slot[1]);
            }
        }
        return null;
    }

    static String dayKey(long now) {
        Calendar c = Calendar.getInstance(KST);
        c.setTimeInMillis(now);
        return String.format(Locale.US, "%04d-%02d-%02d",
                c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH));
    }

    // ── 공고 데이터 ──────────────────────────────────────────────────────

    static JSONObject fetchJobs() {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(REMOTE_JOBS_URL).openConnection();
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(20000);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Cache-Control", "no-cache");
            if (conn.getResponseCode() != HttpURLConnection.HTTP_OK) {
                return null;
            }
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            try (InputStream in = conn.getInputStream()) {
                byte[] chunk = new byte[32 * 1024];
                int read;
                while ((read = in.read(chunk)) != -1) {
                    buf.write(chunk, 0, read);
                }
            }
            return new JSONObject(new String(buf.toByteArray(), StandardCharsets.UTF_8));
        } catch (Exception e) {
            Log.w(TAG, "alert jobs fetch: " + e.getMessage());
            return null;
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    static Set<String> stringSet(JSONArray arr) {
        Set<String> out = new HashSet<>();
        if (arr == null) return out;
        for (int i = 0; i < arr.length(); i++) {
            String s = arr.optString(i, "");
            if (!s.isEmpty()) out.add(s);
        }
        return out;
    }

    /** 마감일이 지난 공고인지 (마감일을 모르는 상시·수시 공고는 진행 중으로 본다) — tax/index.html isJobClosed 와 같음 */
    static boolean isClosed(JSONObject job) {
        if (job == null) return false;
        Long t = deadlineTime(job.optString("deadline", ""));
        return t != null && t < System.currentTimeMillis();
    }

    static Long deadlineTime(String raw) {
        String s = raw == null ? "" : raw.trim();
        if (s.isEmpty()) return null;
        if (P_ALWAYS.matcher(s).find()) return null;
        int y, mo, d;
        Integer hh = null, mi = null;
        Matcher m = P_FULL.matcher(s);
        if (m.find()) {
            y = parseInt(m.group(1));
            mo = parseInt(m.group(2));
            d = parseInt(m.group(3));
            Matcher t = P_TIME.matcher(s);
            if (t.find()) {
                int th = parseInt(t.group(1));
                int tm = parseInt(t.group(2));
                if (!(mo == th && d == tm)) {
                    hh = th;
                    mi = tm;
                }
            }
        } else {
            Matcher m2 = P_MD.matcher(s);
            if (!m2.find()) return null;
            mo = parseInt(m2.group(1));
            d = parseInt(m2.group(2));
            if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
            Calendar now = Calendar.getInstance();
            y = now.get(Calendar.YEAR);
            Calendar probe = Calendar.getInstance();
            probe.clear();
            probe.set(y, mo - 1, d, 23, 59, 59);
            if (probe.getTimeInMillis() < System.currentTimeMillis() - 183L * 24 * 3600 * 1000L) {
                y = y + 1;
            }
        }
        if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
        int h = (hh == null || hh > 23) ? 23 : hh;
        int mnt = (mi == null || mi > 59) ? 59 : mi;
        Calendar dt = Calendar.getInstance();
        dt.clear();
        dt.set(y, mo - 1, d, h, mnt, 59);
        return dt.getTimeInMillis();
    }

    private static int parseInt(String s) {
        try {
            return Integer.parseInt(s.trim());
        } catch (Exception e) {
            return 0;
        }
    }

    // ── 지역 매칭 (jobMatchesRegion 과 같은 규칙) ─────────────────────────

    static String areaSubName(JSONObject j) {
        String area = j.optString("area", "").trim();
        if (area.isEmpty()) return "";
        String reg = j.optString("region", "").trim();
        if (!reg.isEmpty() && area.startsWith(reg + " ")) {
            area = area.substring(reg.length() + 1).trim();
        }
        if (area.isEmpty() || area.equals(reg)) return "";
        return area;
    }

    private static boolean isKnownRegion(String r) {
        for (String k : KNOWN_REGIONS) {
            if (k.equals(r)) return true;
        }
        return false;
    }

    /** 키 형식: '시·도::시·군·구' / '시·도::*'(시·도 전체) / '시·도::-제외지역' */
    static boolean matchesRegion(JSONObject j, String key) {
        int sep = key == null ? -1 : key.indexOf("::");
        if (sep <= 0) return true;
        String region = key.substring(0, sep);
        String sub = key.substring(sep + 2);
        if (sub.isEmpty()) sub = "*";
        String jr = j.optString("region", "").trim();
        if ("전체".equals(region)) return true;
        if ("기타".equals(region)) return !isKnownRegion(jr);
        if (!jr.equals(region)) return false;
        if ("*".equals(sub)) return true;
        String subName = areaSubName(j);
        if (sub.startsWith("-")) {
            String ex = sub.substring(1);
            if (subName.isEmpty()) return true;
            return !(subName.equals(ex) || subName.startsWith(ex + " "));
        }
        if (subName.isEmpty()) return false;
        return subName.equals(sub) || subName.startsWith(sub + " ");
    }

    private static String subLabel(String sub) {
        if ("*".equals(sub)) return "전체";
        if (sub.startsWith("-")) return sub.substring(1) + " 제외";
        return sub;
    }

    /**
     * 알림 문구용 지역 요약 (tax/index.html fjAlertRegionSummary 와 같은 결과).
     * 예: ['서울::도봉구','서울::노원구'] → "서울 도봉구 · 노원구"
     */
    static String regionSummary(JSONArray keys) {
        LinkedHashMap<String, List<String>> groups = new LinkedHashMap<>();
        if (keys != null) {
            for (int i = 0; i < keys.length(); i++) {
                String k = keys.optString(i, "");
                int sep = k.indexOf("::");
                if (sep <= 0) continue;
                String region = k.substring(0, sep);
                String sub = k.substring(sep + 2);
                if (sub.isEmpty()) sub = "*";
                List<String> subs = groups.get(region);
                if (subs == null) {
                    subs = new ArrayList<>();
                    groups.put(region, subs);
                }
                if (!subs.contains(sub)) subs.add(sub);
            }
        }
        if (groups.isEmpty()) return "";
        if (groups.size() == 1) {
            Map.Entry<String, List<String>> e = groups.entrySet().iterator().next();
            List<String> names = new ArrayList<>();
            for (String s : e.getValue()) names.add(subLabel(s));
            if (names.size() <= 3) return e.getKey() + " " + join(names, " · ");
            return e.getKey() + " " + join(names.subList(0, 2), " · ") + " 외 " + (names.size() - 2) + "곳";
        }
        // 시·도가 여러 개면 시·도끼리 묶어서: "서울 도봉구 · 노원구 · 경기 수원시"
        List<String> phrases = new ArrayList<>();
        for (Map.Entry<String, List<String>> e : groups.entrySet()) {
            List<String> names = new ArrayList<>();
            for (String s : e.getValue()) names.add(subLabel(s));
            if (names.size() <= 2) phrases.add(e.getKey() + " " + join(names, " · "));
            else phrases.add(e.getKey() + " " + names.get(0) + " 외 " + (names.size() - 1) + "곳");
        }
        if (phrases.size() <= 3) return join(phrases, " · ");
        return join(phrases.subList(0, 3), " · ") + " 외 " + (phrases.size() - 3) + "곳";
    }

    private static String join(List<String> parts, String sep) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < parts.size(); i++) {
            if (i > 0) sb.append(sep);
            sb.append(parts.get(i));
        }
        return sb.toString();
    }

    static String alertText(JSONArray regions, int count) {
        return regionSummary(regions) + "에 새 공고 " + count + "건이 올라왔어요!";
    }

    // ── 시스템 알림 ──────────────────────────────────────────────────────

    private static void ensureChannel(Context ctx) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null || nm.getNotificationChannel(CHANNEL_ID) != null) return;
            NotificationChannel ch = new NotificationChannel(
                    CHANNEL_ID, "관심 지역 새 공고 알림", NotificationManager.IMPORTANCE_DEFAULT);
            ch.setDescription("관심 지역에 새 채용공고가 올라오면 알려드려요");
            nm.createNotificationChannel(ch);
        }
    }

    /** 알림을 누르면 MainActivity 가 열리며 alert_regions 로 그 지역 필터를 건다 */
    static void postNotification(Context ctx, JSONObject item) {
        try {
            if (!notificationsAllowed(ctx)) return;
            // Android 13+: POST_NOTIFICATIONS 가 허용돼 있을 때만 알림을 띄운다
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                    && ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                return;
            }
            ensureChannel(ctx);
            JSONArray regions = item.optJSONArray("regions");
            if (regions == null) regions = new JSONArray();
            int count = item.optInt("count", 0);
            String text = alertText(regions, count);

            Intent intent = new Intent(ctx, MainActivity.class);
            intent.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            intent.putExtra(MainActivity.EXTRA_ALERT_REGIONS, regions.toString());
            intent.putExtra(MainActivity.EXTRA_ALERT_ID, item.optString("id", ""));
            int piFlags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                piFlags |= PendingIntent.FLAG_IMMUTABLE;
            }
            PendingIntent pi = PendingIntent.getActivity(ctx, NOTIFICATION_ID, intent, piFlags);

            NotificationCompat.Builder b = new NotificationCompat.Builder(ctx, CHANNEL_ID)
                    .setSmallIcon(R.drawable.ic_stat_alert)
                    .setContentTitle("관심 지역 새 공고")
                    .setContentText(text)
                    .setStyle(new NotificationCompat.BigTextStyle().bigText(text))
                    .setContentIntent(pi)
                    .setAutoCancel(true)
                    .setOnlyAlertOnce(false)
                    .setColor(0xFF2F7BE8)
                    .setPriority(NotificationCompat.PRIORITY_DEFAULT);
            NotificationManagerCompat.from(ctx).notify(NOTIFICATION_ID, b.build());
        } catch (Exception e) {
            Log.w(TAG, "alert notify: " + e.getMessage());
        }
    }

    static void cancelNotification(Context ctx) {
        try {
            NotificationManagerCompat.from(ctx).cancel(NOTIFICATION_ID);
        } catch (Exception e) {
            // 무시
        }
    }
}
