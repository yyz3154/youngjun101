package io.github.yyz3154.freejobs;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * 위젯 상단의 '시간표 1 ⌄' 드롭다운을 눌렀을 때 뜨는 경량 선택 다이얼로그.
 * 3개 시간표 이름 중 하나를 탭하면 즉시 active_id를 저장하고 위젯을 다시 그린 뒤 닫힌다.
 */
public class WidgetPickerActivity extends Activity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        Window window = getWindow();
        window.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        WindowManager.LayoutParams lp = window.getAttributes();
        lp.dimAmount = 0.42f;
        window.setAttributes(lp);
        window.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);

        final float dp = getResources().getDisplayMetrics().density;

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.TRANSPARENT);
        root.setLayoutParams(new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        root.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                finish();
            }
        });

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(18, dp), dp(18, dp), dp(18, dp), dp(18, dp));
        card.setClickable(true);
        card.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                // 카드 안쪽 빈 영역을 눌렀을 때는 닫지 않는다.
            }
        });
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setColor(Color.WHITE);
        cardBg.setCornerRadius(dp(22, dp));
        card.setBackground(cardBg);
        card.setElevation(dp(14, dp));

        FrameLayout.LayoutParams cardLp = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER);
        cardLp.leftMargin = dp(28, dp);
        cardLp.rightMargin = dp(28, dp);
        root.addView(card, cardLp);

        TextView title = new TextView(this);
        title.setText("시간표 선택");
        title.setTextColor(0xFF191F28);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 18);
        title.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        title.setIncludeFontPadding(false);
        card.addView(title);

        TextView sub = new TextView(this);
        sub.setText("홈 화면 위젯에 보여 줄 시간표를 고르세요");
        sub.setTextColor(0xFF8B95A1);
        sub.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        sub.setTypeface(Typeface.create("sans-serif", Typeface.NORMAL));
        sub.setPadding(0, dp(7, dp), 0, dp(10, dp));
        card.addView(sub);

        ScheduleWidgetProvider.WidgetData data = ScheduleWidgetProvider.loadData(this);
        for (int i = 0; i < data.timetables.size(); i++) {
            final ScheduleWidgetProvider.Timetable t = data.timetables.get(i);
            boolean active = t.id.equals(data.activeId);

            TextView row = new TextView(this);
            row.setText((active ? "✓  " : "") + t.name);
            row.setContentDescription(t.name + (active ? " 선택됨" : " 선택"));
            row.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14.5f);
            row.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setIncludeFontPadding(false);
            row.setPadding(dp(16, dp), 0, dp(16, dp), 0);
            row.setMinHeight(dp(50, dp));
            row.setAllCaps(false);

            GradientDrawable bg = new GradientDrawable();
            bg.setCornerRadius(dp(14, dp));
            if (active) {
                bg.setColor(0xFFEAF3FF);
                bg.setStroke(Math.max(1, dp(1.5f, dp)), 0xFF3182F6);
                row.setTextColor(0xFF3182F6);
            } else {
                bg.setColor(0xFFF2F4F6);
                row.setTextColor(0xFF191F28);
            }
            row.setBackground(bg);
            row.setClickable(true);
            row.setFocusable(true);
            row.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    ScheduleWidgetProvider.setActiveId(WidgetPickerActivity.this, t.id);
                    ScheduleWidgetProvider.refreshAll(WidgetPickerActivity.this);
                    finish();
                }
            });

            LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            rowLp.topMargin = dp(i == 0 ? 2 : 8, dp);
            card.addView(row, rowLp);
        }

        setContentView(root);
    }

    private static int dp(float value, float density) {
        return Math.max(1, Math.round(value * density));
    }
}
