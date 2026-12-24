package io.github.yyz3154.freejobs;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.util.Calendar;
import java.util.TimeZone;

/**
 * v1.0.15 관심 지역 알림의 순수 로직(지역 매칭·요약 문구·마감 판정·업데이트 회차) 단위 테스트.
 * tax/index.html 의 jobMatchesRegion / fjAlertRegionSummary / isJobClosed 와 같은 결과가 나와야 한다.
 */
public class JobAlertTest {

    private static JSONObject job(String region, String area, String deadline) throws Exception {
        JSONObject j = new JSONObject();
        j.put("id", "t1");
        j.put("region", region);
        j.put("area", area);
        j.put("deadline", deadline == null ? "" : deadline);
        return j;
    }

    private static JSONArray keys(String... k) {
        JSONArray a = new JSONArray();
        for (String s : k) a.put(s);
        return a;
    }

    private static long kstMillis(int y, int mo, int d, int h, int mi) {
        Calendar c = Calendar.getInstance(TimeZone.getTimeZone("Asia/Seoul"));
        c.clear();
        c.set(y, mo - 1, d, h, mi, 0);
        return c.getTimeInMillis();
    }

    private static String ymd(Calendar c) {
        return c.get(Calendar.YEAR) + "-" + String.format("%02d-%02d", c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH));
    }

    @Test
    public void regionSummary_singleRegion_listsDistricts() {
        assertEquals("서울 도봉구 · 노원구", JobAlert.regionSummary(keys("서울::도봉구", "서울::노원구")));
        assertEquals("서울 도봉구 · 노원구 · 마포구", JobAlert.regionSummary(keys("서울::도봉구", "서울::노원구", "서울::마포구")));
        assertEquals("서울 도봉구 · 노원구 외 2곳", JobAlert.regionSummary(keys("서울::도봉구", "서울::노원구", "서울::마포구", "서울::강남구")));
    }

    @Test
    public void regionSummary_multiRegion_groupsBySido() {
        assertEquals("서울 도봉구 · 노원구 · 경기 수원시", JobAlert.regionSummary(keys("서울::도봉구", "서울::노원구", "경기::수원시")));
        assertEquals("서울 도봉구 · 경기 수원시", JobAlert.regionSummary(keys("서울::도봉구", "경기::수원시")));
        assertEquals("서울 도봉구 · 노원구 · 경기 수원시 · 부산 해운대구",
                JobAlert.regionSummary(keys("서울::도봉구", "서울::노원구", "경기::수원시", "부산::해운대구")));
        assertEquals("서울 도봉구 · 노원구 · 경기 수원시 · 부산 해운대구 외 1곳",
                JobAlert.regionSummary(keys("서울::도봉구", "서울::노원구", "경기::수원시", "부산::해운대구", "충북::청주시")));
    }

    @Test
    public void regionSummary_wholeRegionAndExclusion() {
        assertEquals("서울 전체", JobAlert.regionSummary(keys("서울::*")));
        assertEquals("서울 전체 · 강남구 제외", JobAlert.regionSummary(keys("서울::*", "서울::-강남구")));
        assertEquals("", JobAlert.regionSummary(keys()));
    }

    @Test
    public void alertText_regionAndCountOnly() {
        String t = JobAlert.alertText(keys("서울::도봉구", "서울::노원구"), 4);
        assertEquals("서울 도봉구 · 노원구에 새 공고 4건이 올라왔어요!", t);
        // 종목·학교명은 문구에 들어가지 않는다 (지역 키에만 의존)
        assertFalse(t.contains("배드민턴"));
        assertFalse(t.contains("초등학교"));
    }

    @Test
    public void matchesRegion_districtWholeAndExclusion() throws Exception {
        JSONObject dobong = job("서울", "서울 도봉구", "2027-01-15");
        assertTrue(JobAlert.matchesRegion(dobong, "서울::도봉구"));
        assertFalse(JobAlert.matchesRegion(dobong, "서울::노원구"));
        assertTrue(JobAlert.matchesRegion(dobong, "서울::*"));
        assertFalse(JobAlert.matchesRegion(dobong, "서울::-도봉구"));
        assertTrue(JobAlert.matchesRegion(dobong, "서울::-강남구"));
        assertFalse(JobAlert.matchesRegion(dobong, "경기::*"));
        assertTrue(JobAlert.matchesRegion(dobong, "전체::*"));

        JSONObject suwon = job("경기", "경기 수원시 영통구", "2027-01-15");
        assertTrue(JobAlert.matchesRegion(suwon, "경기::수원시"));
        assertFalse(JobAlert.matchesRegion(suwon, "경기::성남시"));

        JSONObject sejong = job("세종", "세종", "2027-01-15");
        assertTrue(JobAlert.matchesRegion(sejong, "세종::*"));
        assertFalse(JobAlert.matchesRegion(sejong, "세종::중구"));
    }

    @Test
    public void matchesRegion_multipleKeysOr() throws Exception {
        JSONObject nowon = job("서울", "서울 노원구", "2027-01-15");
        assertTrue(JobAlert.matchesRegion(nowon, "서울::도봉구") || JobAlert.matchesRegion(nowon, "서울::노원구"));
    }

    @Test
    public void deadline_pastClosed_futureOpen_alwaysOpen() throws Exception {
        Calendar now = Calendar.getInstance(TimeZone.getTimeZone("Asia/Seoul"));
        Calendar past = (Calendar) now.clone(); past.add(Calendar.DAY_OF_MONTH, -2);
        Calendar future = (Calendar) now.clone(); future.add(Calendar.DAY_OF_MONTH, 3);

        assertTrue(JobAlert.isClosed(job("서울", "서울 도봉구", ymd(past))));
        assertFalse(JobAlert.isClosed(job("서울", "서울 도봉구", ymd(future))));
        assertFalse(JobAlert.isClosed(job("서울", "서울 도봉구", ymd(future) + " 11:00")));
        assertFalse(JobAlert.isClosed(job("서울", "서울 도봉구", "상시채용")));
        assertFalse(JobAlert.isClosed(job("서울", "서울 도봉구", "수시")));
        assertNull(JobAlert.deadlineTime("상시채용"));
        assertNull(JobAlert.deadlineTime(""));
        assertNotNull(JobAlert.deadlineTime("2026-12-30 11:00"));
        assertNotNull(JobAlert.deadlineTime("2026-12-30"));

        // 시간까지 적힌 마감: 오늘 지난 시각이면 마감, 아직 안 지났으면 진행 중
        Calendar today = (Calendar) now.clone();
        String d = ymd(today);
        if (now.get(Calendar.HOUR_OF_DAY) >= 2) {
            assertTrue(JobAlert.isClosed(job("서울", "서울 도봉구", d + " 00:01")));
        }
        if (now.get(Calendar.HOUR_OF_DAY) <= 21) {
            assertFalse(JobAlert.isClosed(job("서울", "서울 도봉구", d + " 23:59")));
        }
    }

    @Test
    public void updateSlots_threeTimesADayKst() {
        assertNull(JobAlert.currentSlotKey(kstMillis(2026, 12, 24, 8, 20)));
        assertEquals("2026-12-24 08:35", JobAlert.currentSlotKey(kstMillis(2026, 12, 24, 8, 35)));
        assertEquals("2026-12-24 08:35", JobAlert.currentSlotKey(kstMillis(2026, 12, 24, 12, 34)));
        assertEquals("2026-12-24 12:35", JobAlert.currentSlotKey(kstMillis(2026, 12, 24, 12, 35)));
        assertEquals("2026-12-24 18:35", JobAlert.currentSlotKey(kstMillis(2026, 12, 24, 18, 40)));
        assertEquals("2026-12-24 18:35", JobAlert.currentSlotKey(kstMillis(2026, 12, 24, 23, 59)));
    }

    @Test
    public void dayKey_usesKstDate() {
        assertEquals("2026-12-24", JobAlert.dayKey(kstMillis(2026, 12, 24, 23, 59)));
        assertEquals("2026-12-25", JobAlert.dayKey(kstMillis(2026, 12, 25, 0, 10)));
    }

    @Test
    public void dailyCapAndInboxLimitAreThreeAndThirty() {
        assertEquals(3, JobAlert.DAILY_CAP);
        assertEquals(30, JobAlert.MAX_ALERTS);
    }
}
