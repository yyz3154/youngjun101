package io.github.yyz3154.freejobs;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/**
 * v1.0.15: 관심 지역 새 공고 알림 — 백그라운드 확인(WorkManager, 비용 0원·서버 없음).
 *
 * 사용자가 알림을 켜고 관심 지역을 저장했을 때만 15분 주기로 불린다.
 * 다만 실제로 jobs.json 을 받아오는 건 하루 3번(08:30·12:30·18:30 업데이트 뒤 08:35·12:35·18:35 회차)뿐 —
 * 같은 회차는 last_slot 으로 한 번만 확인한다.
 * 처음 보는 공고 id 중 '진행 중 + 관심 지역'인 것만 세어, 1건 이상이면 알림 1건(지역+건수만)으로 묶어 띄운다.
 * 하루 최대 3번(DAILY_CAP) 넘게 울리지 않는다.
 */
public class JobAlertWorker extends Worker {

    private static final String TAG = "FreeJobs";

    public JobAlertWorker(@NonNull Context context, @NonNull WorkerParameters params) {
        super(context, params);
    }

    @NonNull
    @Override
    public Result doWork() {
        Context ctx = getApplicationContext();
        try {
            SharedPreferences sp = JobAlert.prefs(ctx);
            boolean on = sp.getBoolean("on", false);
            JSONArray regions = new JSONArray(sp.getString("regions", "[]"));
            if (!on || regions.length() == 0) {
                return Result.success();     // 꺼져 있으면 아무것도 하지 않는다
            }

            long now = System.currentTimeMillis();
            String slot = JobAlert.currentSlotKey(now);
            if (slot == null) {
                return Result.success();     // 08:35 이전 — 아직 오늘 첫 업데이트 전
            }
            if (slot.equals(sp.getString("last_slot", ""))) {
                return Result.success();     // 이번 회차는 이미 확인했다
            }

            JSONObject data = JobAlert.fetchJobs();
            if (data == null || data.optJSONArray("jobs") == null) {
                return Result.retry();       // 네트워크 실패 — 다음 회차·재시도에서 다시 확인
            }
            JSONArray jobs = data.optJSONArray("jobs");
            String updatedAt = data.optString("updatedAt", "");

            Set<String> seen = JobAlert.stringSet(new JSONArray(sp.getString("seen_ids", "[]")));
            JSONArray allIds = new JSONArray();
            List<JSONObject> fresh = new ArrayList<>();
            for (int i = 0; i < jobs.length(); i++) {
                JSONObject j = jobs.optJSONObject(i);
                if (j == null) continue;
                String id = j.optString("id", "");
                if (id.isEmpty()) continue;
                allIds.put(id);
                if (!seen.isEmpty() && !seen.contains(id)) {
                    fresh.add(j);
                }
            }

            SharedPreferences.Editor ed = sp.edit();
            ed.putString("last_slot", slot);
            ed.putString("seen_ids", allIds.toString());
            ed.putString("seen_updated_at", updatedAt);

            if (seen.isEmpty()) {
                // 첫 기준선 — 여태 있던 공고로는 알리지 않는다
                ed.apply();
                return Result.success();
            }

            // 진행 중(마감 전) 공고만
            List<JSONObject> active = new ArrayList<>();
            for (JSONObject j : fresh) {
                if (!JobAlert.isClosed(j)) active.add(j);
            }

            // 관심 지역 중 새 공고가 실제로 올라온 지역만 골라 그 지역으로 안내한다
            JSONArray matchedKeys = new JSONArray();
            List<JSONObject> matched = new ArrayList<>();
            for (int r = 0; r < regions.length(); r++) {
                String key = regions.optString(r, "");
                if (key.indexOf("::") <= 0) continue;
                boolean any = false;
                for (JSONObject j : active) {
                    if (JobAlert.matchesRegion(j, key)) {
                        any = true;
                        if (!matched.contains(j)) matched.add(j);
                    }
                }
                if (any) matchedKeys.put(key);
            }

            int count = matched.size();
            if (count <= 0) {
                ed.apply();
                return Result.success();
            }

            String day = JobAlert.dayKey(now);
            int used = day.equals(sp.getString("notify_day", "")) ? sp.getInt("notify_count", 0) : 0;
            if (used >= JobAlert.DAILY_CAP) {
                ed.apply();                  // 하루 상한(3번)을 넘으면 알림만 거른다
                return Result.success();
            }

            JSONObject item = new JSONObject();
            item.put("id", "a-" + now);
            item.put("ts", now);
            item.put("updatedAt", updatedAt);
            item.put("count", count);
            item.put("regions", matchedKeys);
            item.put("read", false);

            JSONArray alerts = new JSONArray(sp.getString("alerts", "[]"));
            JSONArray next = new JSONArray();
            next.put(item);
            for (int i = 0; i < alerts.length() && next.length() < JobAlert.MAX_ALERTS; i++) {
                next.put(alerts.opt(i));
            }
            ed.putString("alerts", next.toString());
            ed.putInt("unread", sp.getInt("unread", 0) + 1);
            ed.putString("notify_day", day);
            ed.putInt("notify_count", used + 1);
            ed.apply();

            JobAlert.postNotification(ctx, item);
            Log.i(TAG, "JobAlertWorker notified: count=" + count);
            return Result.success();
        } catch (Exception e) {
            Log.w(TAG, "JobAlertWorker error: " + e.getMessage());
            return Result.success();
        }
    }
}
