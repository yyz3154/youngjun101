#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#define MAX_RECORDS 100
#define NAME_LEN 64
#define DATE_LEN 16

/* 수입 구분 */
typedef enum {
    TYPE_AFTER_SCHOOL = 1, /* 방과후 학교 강사 */
    TYPE_FREELANCER = 2    /* 일반 프리랜서/레슨 */
} IncomeType;

/* 방과후 정산 방식 */
typedef enum {
    MODE_STUDENT = 1, /* 학생수 x 월단가 (4회 기준) */
    MODE_SESSION = 2  /* 차시(회차)당 급여 */
} AfterSchoolMode;

/* 수입 기록 구조체 */
typedef struct {
    int id;
    IncomeType type;
    char name[NAME_LEN];      /* 학교명 또는 수입처명 */
    char date[DATE_LEN];      /* 기준 월/일 (예: 2026-12) */
    long long gross;          /* 세전 금액 */
    double tax_rate;          /* 공제율 (예: 0.033, 0.022, 0.0) */
    long long tax;            /* 원천징수 세금 (10원 미만 절사) */
    long long net;            /* 실수령액 (세전 - 세금) */
    int is_paid;              /* 1: 입금완료, 0: 입금대기 */

    /* 방과후 상세 정보 */
    AfterSchoolMode af_mode;
    int students;             /* 인원수 */
    int sessions;             /* 수업 횟수 또는 차시 */
    long long unit_price;     /* 단가 */
} IncomeRecord;

IncomeRecord g_records[MAX_RECORDS];
int g_record_count = 0;
int g_next_id = 1;

/* 원천징수 세금 계산 (10원 미만 절사 국세청 원칙) */
long long calculate_tax(long long gross, double rate) {
    if (gross <= 0 || rate <= 0.0) return 0;
    long long raw_tax = (long long)floor((double)gross * rate);
    return (raw_tax / 10) * 10;
}

/* 숫자 3자리 콤마 포맷 출력 */
void print_money(long long amount) {
    char buf[64];
    char formatted[64];
    sprintf(buf, "%lld", amount);
    int len = strlen(buf);
    int f_idx = 0;
    for (int i = 0; i < len; i++) {
        if (i > 0 && (len - i) % 3 == 0) {
            formatted[f_idx++] = ',';
        }
        formatted[f_idx++] = buf[i];
    }
    formatted[f_idx] = '\0';
    printf("%s원", formatted);
}

/* 1. 방과후 정산 추가 */
void add_after_school(void) {
    if (g_record_count >= MAX_RECORDS) {
        printf("\n[오류] 저장 공간이 가득 찼습니다.\n");
        return;
    }

    IncomeRecord rec;
    memset(&rec, 0, sizeof(rec));
    rec.id = g_next_id++;
    rec.type = TYPE_AFTER_SCHOOL;

    printf("\n=== [1] 방과후 수업 정산 등록 ===\n");
    printf("학교명 입력 (예: 신자초): ");
    scanf("%63s", rec.name);

    printf("해당 월 입력 (예: 2026-12): ");
    scanf("%15s", rec.date);

    int mode_choice = 1;
    printf("\n[정산 방식 선택]\n");
    printf("1. 인원수 x 1인당 월단가 (수업일수/4회 기준)\n");
    printf("2. 차시당(회당) 고정 급여 (차시수 x 차시단가)\n");
    printf("선택 (1 또는 2): ");
    scanf("%d", &mode_choice);

    if (mode_choice == 2) {
        rec.af_mode = MODE_SESSION;
        printf("수업 차시수 입력 (예: 16): ");
        scanf("%d", &rec.sessions);
        printf("차시당 단가 입력 (예: 40000): ");
        scanf("%lld", &rec.unit_price);
        rec.gross = (long long)rec.sessions * rec.unit_price;
    } else {
        rec.af_mode = MODE_STUDENT;
        printf("학생 수 입력 (예: 20): ");
        scanf("%d", &rec.students);
        printf("1인당 월 수강료(4회 기준) 입력 (예: 30000): ");
        scanf("%lld", &rec.unit_price);
        printf("이번 달 진행 횟수 입력 (예: 4): ");
        scanf("%d", &rec.sessions);
        rec.gross = (long long)floor((double)rec.students * (double)rec.unit_price * ((double)rec.sessions / 4.0));
    }

    printf("\n[공제율 설정]\n");
    printf("1. 세금 없음 (0%% - 개인레슨 등 전액 수령)\n");
    printf("2. 프리랜서 기본 (3.3%% 원천징수)\n");
    printf("3. 개정 세법 (2.2%% 원천징수)\n");
    printf("4. 실제 통장 입금액으로 역산\n");
    printf("5. 직접 공제율 입력 (%%)\n");
    printf("선택 (1~5): ");

    int rate_choice = 2;
    scanf("%d", &rate_choice);

    if (rate_choice == 1) {
        rec.tax_rate = 0.0;
    } else if (rate_choice == 2) {
        rec.tax_rate = 0.033;
    } else if (rate_choice == 3) {
        rec.tax_rate = 0.022;
    } else if (rate_choice == 4) {
        long long actual_net = 0;
        printf("통장에 실제 입금된(또는 될) 금액 입력: ");
        scanf("%lld", &actual_net);
        if (rec.gross > 0 && actual_net > 0 && actual_net < rec.gross) {
            rec.tax_rate = (double)(rec.gross - actual_net) / (double)rec.gross;
            printf(">> 세전 대비 차액으로 계산된 공제율: %.2f%%\n", rec.tax_rate * 100.0);
        } else {
            printf(">> 입금액이 올바르지 않아 기본 3.3%%로 적용합니다.\n");
            rec.tax_rate = 0.033;
        }
    } else {
        double custom_rate = 3.3;
        printf("공제율 입력 (%% 단위, 예: 3.63 또는 4.15): ");
        scanf("%lf", &custom_rate);
        rec.tax_rate = custom_rate / 100.0;
    }

    rec.tax = calculate_tax(rec.gross, rec.tax_rate);
    rec.net = rec.gross - rec.tax;

    printf("\n[입금 상태]\n");
    printf("1. 입금 완료 (통장에 들어옴)\n");
    printf("2. 입금 대기 (아직 안 들어옴)\n");
    printf("선택 (1 또는 2): ");
    int paid_choice = 1;
    scanf("%d", &paid_choice);
    rec.is_paid = (paid_choice == 1) ? 1 : 0;

    g_records[g_record_count++] = rec;

    printf("\n>>> 등록 완료!\n");
    printf("· 학교: %s (%s)\n", rec.name, rec.date);
    printf("· 세전 금액: "); print_money(rec.gross); printf("\n");
    printf("· 공제액 (%.2f%%): ", rec.tax_rate * 100.0); print_money(rec.tax); printf("\n");
    printf("· 예상 실수령액: "); print_money(rec.net);
    printf(" [%s]\n", rec.is_paid ? "입금완료" : "입금대기");
}

/* 2. 일반 프리랜서 수입 추가 */
void add_freelancer_income(void) {
    if (g_record_count >= MAX_RECORDS) {
        printf("\n[오류] 저장 공간이 가득 찼습니다.\n");
        return;
    }

    IncomeRecord rec;
    memset(&rec, 0, sizeof(rec));
    rec.id = g_next_id++;
    rec.type = TYPE_FREELANCER;

    printf("\n=== [2] 일반 프리랜서 / 레슨 수입 등록 ===\n");
    printf("수입처/내용 입력 (예: 반포 개인레슨): ");
    scanf("%63s", rec.name);

    printf("해당 월 입력 (예: 2026-12): ");
    scanf("%15s", rec.date);

    printf("세전 금액 입력 (예: 500000): ");
    scanf("%lld", &rec.gross);

    printf("\n[공제율 선택]\n");
    printf("1. 프리랜서 3.3%% 원천징수\n");
    printf("2. 세금 없음 0%% (전액 실수령)\n");
    printf("3. 개정 세법 2.2%%\n");
    printf("4. 직접 입력 (%%)\n");
    printf("선택 (1~4): ");
    int choice = 1;
    scanf("%d", &choice);

    if (choice == 1) rec.tax_rate = 0.033;
    else if (choice == 2) rec.tax_rate = 0.0;
    else if (choice == 3) rec.tax_rate = 0.022;
    else {
        double r = 3.3;
        printf("공제율 입력 (%%): ");
        scanf("%lf", &r);
        rec.tax_rate = r / 100.0;
    }

    rec.tax = calculate_tax(rec.gross, rec.tax_rate);
    rec.net = rec.gross - rec.tax;

    printf("\n[입금 상태]\n");
    printf("1. 입금 완료\n2. 입금 대기\n선택 (1/2): ");
    int paid = 1;
    scanf("%d", &paid);
    rec.is_paid = (paid == 1) ? 1 : 0;

    g_records[g_record_count++] = rec;

    printf("\n>>> 등록 완료!\n");
    printf("· 내용: %s (%s)\n", rec.name, rec.date);
    printf("· 실수령액: "); print_money(rec.net);
    printf(" (세전 "); print_money(rec.gross);
    printf(" / 공제 "); print_money(rec.tax);
    printf(") [%s]\n", rec.is_paid ? "입금완료" : "입금대기");
}

/* 3. 전체 목록 및 월별 조회 */
void view_records(void) {
    if (g_record_count == 0) {
        printf("\n등록된 수입 내역이 없습니다.\n");
        return;
    }

    char filter_month[DATE_LEN] = "";
    printf("\n조회할 월 입력 (전체 조회는 Enter 또는 0 입력): ");
    scanf("%15s", filter_month);

    int filter_all = (strcmp(filter_month, "0") == 0 || strlen(filter_month) == 0);

    long long total_gross = 0;
    long long total_tax = 0;
    long long total_net_paid = 0;     /* 입금 완료된 실수령액 */
    long long total_net_pending = 0;  /* 입금 대기 중인 금액 */

    printf("\n=========================================================================================\n");
    printf("%-4s | %-7s | %-16s | %-10s | %-10s | %-10s | %-8s\n",
           "ID", "월", "내용/학교명", "세전금액", "공제세금", "실수령액", "입금상태");
    printf("-----------------------------------------------------------------------------------------\n");

    for (int i = 0; i < g_record_count; i++) {
        IncomeRecord *r = &g_records[i];
        if (!filter_all && strstr(r->date, filter_month) == NULL) {
            continue;
        }

        printf("%-4d | %-7s | %-16s | ", r->id, r->date, r->name);
        print_money(r->gross); printf(" | ");
        print_money(r->tax); printf(" | ");
        print_money(r->net); printf(" | ");
        printf("%s\n", r->is_paid ? "입금완료" : "입금대기");

        total_gross += r->gross;
        total_tax += r->tax;
        if (r->is_paid) {
            total_net_paid += r->net;
        } else {
            total_net_pending += r->net;
        }
    }

    printf("=========================================================================================\n");
    printf("▶ [총 집계] (조회 기준)\n");
    printf("· 총 세전수입: "); print_money(total_gross); printf("\n");
    printf("· 총 공제세액: "); print_money(total_tax); printf("\n");
    printf("· 총 실수령액 (입금 완료): "); print_money(total_net_paid); printf("\n");
    if (total_net_pending > 0) {
        printf("· ⚠️ 입금 대기 중인 미수금: "); print_money(total_net_pending); printf("\n");
    }
}

/* 4. 입금 상태 토글 및 삭제 */
void manage_record(void) {
    if (g_record_count == 0) {
        printf("\n수정하거나 삭제할 내역이 없습니다.\n");
        return;
    }

    int target_id;
    printf("\n상태 변경 또는 삭제할 항목의 ID 번호 입력: ");
    scanf("%d", &target_id);

    int found_idx = -1;
    for (int i = 0; i < g_record_count; i++) {
        if (g_records[i].id == target_id) {
            found_idx = i;
            break;
        }
    }

    if (found_idx == -1) {
        printf("해당 ID의 항목을 찾을 수 없습니다.\n");
        return;
    }

    IncomeRecord *r = &g_records[found_idx];
    printf("\n선택 항목: [%d] %s (%s) - ", r->id, r->name, r->date);
    print_money(r->net);
    printf(" 현재상태: [%s]\n", r->is_paid ? "입금완료" : "입금대기");

    printf("1. 입금완료 ↔ 입금대기 상태 전환\n");
    printf("2. 이 항목 삭제\n");
    printf("3. 취소\n");
    printf("선택: ");
    int act = 1;
    scanf("%d", &act);

    if (act == 1) {
        r->is_paid = !r->is_paid;
        printf(">> 입금 상태가 [%s](으)로 변경되었습니다.\n", r->is_paid ? "입금완료" : "입금대기");
    } else if (act == 2) {
        for (int i = found_idx; i < g_record_count - 1; i++) {
            g_records[i] = g_records[i + 1];
        }
        g_record_count--;
        printf(">> 항목이 삭제되었습니다.\n");
    }
}

/* 5. 5월 종합소득세 예상 요약 */
void yearly_tax_summary(void) {
    long long total_gross = 0;
    long long prepaid_tax = 0;

    for (int i = 0; i < g_record_count; i++) {
        total_gross += g_records[i].gross;
        prepaid_tax += g_records[i].tax;
    }

    printf("\n================ [ 연간 종합소득세 추정 요약 ] ================\n");
    printf("· 연간 총수입 (세전): "); print_money(total_gross); printf("\n");
    printf("· 이미 낸 세금 (원천징수 합계): "); print_money(prepaid_tax); printf("\n");

    /* 스포츠 강사/프리랜서 단순경비율 약 65% 가정 */
    double expense_rate = 0.65;
    long long estimated_expense = (long long)floor((double)total_gross * expense_rate);
    long long income_amount = total_gross - estimated_expense; /* 소득금액 */
    long long basic_deduction = 1500000; /* 기본인적공제 150만원 */
    long long tax_base = income_amount > basic_deduction ? (income_amount - basic_deduction) : 0;

    /* 산출세액 (과표 1400만원 이하 6%) */
    long long calculated_tax = (long long)floor((double)tax_base * 0.06);
    long long local_tax = (long long)floor((double)calculated_tax * 0.1);
    long long final_tax = calculated_tax + local_tax;
    long long diff = prepaid_tax - final_tax;

    printf("· 단순경비율(65%%) 추정 필요경비: "); print_money(estimated_expense); printf("\n");
    printf("· 종합소득금액: "); print_money(income_amount); printf("\n");
    printf("· 과세표준 (기본공제 150만 원 차감 후): "); print_money(tax_base); printf("\n");
    printf("· 예상 결정세액(지방세 포함): "); print_money(final_tax); printf("\n");
    printf("---------------------------------------------------------------\n");

    if (diff > 0) {
        printf("★ 5월 종소세 환급 예상액: 약 +"); print_money(diff); printf(" (환급받을 가능성 높음!)\n");
    } else if (diff < 0) {
        printf("⚠️ 5월 종소세 추가납부 예상액: 약 "); print_money(-diff); printf("\n");
    } else {
        printf("· 환급/추가납부 세액이 거의 없습니다.\n");
    }
    printf("※ 실제 세금은 카드소득공제, 타 소득 합산 등에 따라 달라질 수 있습니다.\n");
    printf("===============================================================\n");
}

/* 초기 샘플 데이터 로드 */
void load_sample_data(void) {
    IncomeRecord s1 = { g_next_id++, TYPE_AFTER_SCHOOL, "신자초", "2026-12", 2400000, 0.0363, 87120, 2312880, 1, MODE_STUDENT, 20, 4, 30000 };
    IncomeRecord s2 = { g_next_id++, TYPE_AFTER_SCHOOL, "관악초", "2026-12", 1860000, 0.0147, 27340, 1832660, 1, MODE_SESSION, 0, 31, 60000 };
    IncomeRecord s3 = { g_next_id++, TYPE_FREELANCER, "반포레슨", "2026-12", 1200000, 0.0, 0, 1200000, 1, 0, 0, 0, 0 };
    IncomeRecord s4 = { g_next_id++, TYPE_AFTER_SCHOOL, "길원초", "2026-12", 320000, 0.0357, 11420, 308580, 0, MODE_SESSION, 0, 8, 40000 };

    g_records[g_record_count++] = s1;
    g_records[g_record_count++] = s2;
    g_records[g_record_count++] = s3;
    g_records[g_record_count++] = s4;
}

int main(void) {
    load_sample_data();

    int choice = 0;
    while (1) {
        printf("\n============================================\n");
        printf("    [프리잡스] 프리랜서·방과후 채용·정산 트래커 (C버전)\n");
        printf("============================================\n");
        printf("1. 방과후 학교 정산 추가\n");
        printf("2. 일반 프리랜서 / 개인레슨 수입 추가\n");
        printf("3. 수입 내역 및 월별 실수령액 조회\n");
        printf("4. 입금 상태 변경 (완료/대기) 또는 삭제\n");
        printf("5. 5월 종합소득세 예상 환급액 요약\n");
        printf("0. 프로그램 종료\n");
        printf("--------------------------------------------\n");
        printf("메뉴를 선택하세요: ");

        if (scanf("%d", &choice) != 1) {
            break;
        }

        if (choice == 0) {
            printf("\n프로그램을 종료합니다. 수고하셨습니다!\n");
            break;
        }

        switch (choice) {
            case 1: add_after_school(); break;
            case 2: add_freelancer_income(); break;
            case 3: view_records(); break;
            case 4: manage_record(); break;
            case 5: yearly_tax_summary(); break;
            default: printf("잘못된 입력입니다. 다시 선택해 주세요.\n");
        }
    }

    return 0;
}
