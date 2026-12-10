"""
활동지원사 지원 페이지 (공개)
- 공고별 지원: 주소 끝 ?n=공고번호
- 상시 등록: 공고번호 없이 접속
- 쓰기 전용: 제출한 지원서를 '지원서' 탭에 한 줄 추가할 뿐, 다른 지원서는 읽거나 보여주지 않음
Secrets: [apply] sheet_id, org_name, phone(선택) / [gcp_service_account]
"""
import datetime
import html
import re

import gspread
import streamlit as st
from google.oauth2.service_account import Credentials

HEAD = ["접수일시", "지원구분", "공고번호", "이름", "출생연도", "성별", "연락처", "거주지역", "신입경력", "경력기간",
        "실습이수", "이중근로", "이중근로시간", "가능요일", "가능시간대", "시간상세", "희망근무량", "자차운행", "기타사항",
        "개인정보동의", "상태", "담당자", "메모", "처리일시"]
지역 = ["의창구", "성산구", "마산합포구", "마산회원구", "진해구", "창원시 외"]
요일 = ["월", "화", "수", "목", "금", "토", "일"]
시각 = [f"{h:02d}:{m:02d}" for h in range(0, 24) for m in (0, 30)] + ["24:00"]

CFG = dict(st.secrets.get("apply", {}))
ORG = str(CFG.get("org_name", "") or "")
PHONE = str(CFG.get("phone", "") or "")
공고번호 = str(st.query_params.get("n", "") or "").strip()[:30]

st.set_page_config(page_title="활동지원사 지원", layout="centered")
st.markdown("<style>[data-testid='stToolbar'], [data-testid='stHeaderActionElements'], [data-testid='stMainMenu'] "
            "{display:none !important;}</style>", unsafe_allow_html=True)


@st.cache_resource(show_spinner=False)
def _sh():
    creds = Credentials.from_service_account_info(dict(st.secrets["gcp_service_account"]),
                                                  scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return gspread.authorize(creds).open_by_key(str(CFG["sheet_id"]).strip())


@st.cache_data(ttl=120, show_spinner=False)
def _공고(n):
    """공고 탭에서 해당 번호 1건만 (공개 항목만 반환 · 이용자 성명·특성·메모 제외)"""
    try:
        vals = _sh().worksheet("공고").get_all_values()
    except Exception:
        return None
    h = vals[0] if vals else []
    for r in vals[1:]:
        d = dict(zip(h, r + [""] * (len(h) - len(r))))
        if d.get("공고번호", "").strip() == n:
            return {k: d.get(k, "") for k in ("상태", "지역", "동", "요일", "시작", "종료", "월시간", "자차필요", "내용", "일정", "장애유형", "주요서비스",
                                       "이용자성별", "이용자출생", "일정비고")}
    return None


def _분(t):
    m = re.match(r"(\d{1,2}):(\d{2})", t or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _요일표기(ds):
    idx = sorted(요일.index(d) for d in ds)
    out, i = [], 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and idx[j + 1] == idx[j] + 1:
            j += 1
        out.append(f"{요일[idx[i]]}~{요일[idx[j]]}" if j - i >= 2 else "·".join(요일[k] for k in idx[i:j + 1]))
        i = j + 1
    return "·".join(out)


def _공고슬롯(p):
    g = re.findall(r"([월화수목금토일])\s*(\d{1,2}:\d{2})~(\d{1,2}:\d{2})", p.get("일정", ""))
    if not g:
        g = [(d, p.get("시작", ""), p.get("종료", "")) for d in p.get("요일", "").split(",") if d]
    return [(d, a, b) for d, a, b in g if a and b]


def _슬롯문구(g, 시간표시=True):
    """같은 요일 한 줄 · 시간 구성이 같은 요일끼리 합침 → ['월~금요일 07:00~09:00, 15:00~17:00(하루 4시간)', ...]"""
    날 = {}
    for d, a, b in g:
        날.setdefault(d, set()).add((a, b))
    묶음 = {}
    for d in sorted(날, key=요일.index):
        묶음.setdefault(tuple(sorted(날[d])), []).append(d)
    out = []
    for ts, ds in sorted(묶음.items(), key=lambda x: 요일.index(x[1][0])):
        m = 0
        for a, b in ts:
            x, y = _분(a), _분(b)
            if x is not None and y is not None:
                m += (y if y > x else y + 1440) - x
        h = round(m / 60, 1)
        hs = f"{int(h) if h == int(h) else h}시간"
        out.append(f"{_요일표기(ds)}요일 " + ", ".join(f"{a}~{b}" for a, b in ts)
                   + (f"({'하루 ' if len(ds) > 1 else ''}{hs})" if (h and 시간표시) else ""))
    return out


def _일정문구(p):
    return " / ".join(_슬롯문구(_공고슬롯(p)))


def _시간입력():
    """요일 + 시작·종료 → [시간대 추가] 반복 · 추가 안 한 현재 선택도 포함해 반환"""
    S = st.session_state.setdefault("slots", [])
    v = st.session_state.get("sv", 0)
    요 = st.pills(R("가능 요일") + " (복수 선택)", 요일, selection_mode="multi", key=f"d{v}") or []
    c1, c2 = st.columns(2)
    시작 = c1.selectbox(R("시작 시간"), 시각, index=None, placeholder="선택", key=f"s{v}")
    종료 = c2.selectbox(R("종료 시간"), 시각, index=None, placeholder="선택", key=f"e{v}")
    유효 = bool(요 and 시작 and 종료 and 시작 != 종료)
    if 시작 and 종료 and 종료 < 시작:
        st.caption("익일 종료")
    if st.button("시간대 추가", key=f"add{v}", disabled=not 유효):
        for d in 요:
            if (d, 시작, 종료) not in S:
                S.append((d, 시작, 종료))
        st.session_state["sv"] = v + 1
        st.rerun()
    if S:
        묶음 = {}
        for d, a, b in S:
            묶음.setdefault((a, b), []).append(d)
        for i, ((a, b), ds) in enumerate(묶음.items()):
            x1, x2 = st.columns([5, 1], vertical_alignment="center")
            x1.markdown(f"**{_요일표기(ds)}** &nbsp; {a} \\~ {b}")
            if x2.button("삭제", key=f"rm{i}_{v}", type="tertiary"):
                S[:] = [x for x in S if not ((x[1], x[2]) == (a, b) and x[0] in ds)]
                st.session_state["sv"] = v + 1
                st.rerun()
    대기 = [(d, 시작, 종료) for d in 요] if 유효 else []
    return S + [x for x in 대기 if x not in S]


def _서비스줄(s):
    """'신체: 개인위생관리·체위변경 / 가사: 세탁' → '신체활동 (개인위생관리, 체위변경)\n가사활동 (세탁)'"""
    명 = {"신체": "신체활동", "가사": "가사활동", "사회": "사회활동", "기타": "기타"}
    out = []
    for part in (s or "").split(" / "):
        if not part.strip():
            continue
        k, _, v = part.partition(":")
        세부 = [x.strip() for x in v.split("·") if x.strip()]
        out.append(명.get(k.strip(), k.strip()) + (f" ({', '.join(세부)})" if 세부 else ""))
    return "\n".join(out)


def _ws():
    sh = _sh()
    try:
        ws = sh.worksheet("지원서")
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet("지원서", rows=1000, cols=len(HEAD))
    if ws.row_values(1)[:len(HEAD)] != HEAD:
        ws.update(values=[HEAD], range_name="A1", value_input_option="RAW")
    return ws


def _phone(s):
    d = re.sub(r"[^0-9]", "", s or "")
    if len(d) == 11 and d.startswith("01"):
        return f"{d[:3]}-{d[3:7]}-{d[7:]}"
    if len(d) == 10 and d.startswith("01"):
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    return ""


def R(t):
    return f"**{t}** :red[*]"


시도 = st.session_state.get("tried", False)


현재빠짐 = []


def 표시(항목, 빠짐, 문구="입력 필요"):
    if 빠짐:
        현재빠짐.append(항목)
    if 시도 and 빠짐:
        st.markdown(f"<div style='color:#e03131;font-size:12.5px;margin:-10px 0 6px;'>{문구}</div>", unsafe_allow_html=True)


st.markdown(f"<div style='text-align:center;font-size:22px;font-weight:700;margin-top:4px;'>활동지원사 "
            f"{'지원' if 공고번호 else '상시 등록'}</div>"
            f"<div style='text-align:center;font-size:13px;color:#868e96;margin-bottom:14px;'>{ORG}"
            f"{(' · 공고번호 ' + 공고번호) if 공고번호 else ''}</div>", unsafe_allow_html=True)

if st.session_state.get("apply_done"):
    st.success("접수 완료")
    st.caption("담당자 확인 후 연락 예정" + (f" · 문의 {PHONE}" if PHONE else ""))
    st.stop()

공고 = _공고(공고번호) if 공고번호 else None
if 공고 and 공고["상태"] != "모집중":
    st.info("모집이 마감된 공고")
    st.link_button("상시 등록으로 지원", "https://support-worker-apply.streamlit.app", use_container_width=True)
    st.stop()
if 공고:
    성 = {"여": "여성", "남": "남성"}.get(공고["이용자성별"], "")
    출 = 공고["이용자출생"]
    인적 = " / ".join(x for x in (성 + (f"({출[2:4]}년생)" if len(출) == 4 else ""),
                                ", ".join(t + "장애" for t in 공고["장애유형"].split(",") if t)) if x)
    줄 = [("이용자", 인적), ("서비스 지역", (공고["지역"] + " " + 공고["동"]).strip()),
         ("서비스 내용", _서비스줄(공고["주요서비스"])),
         ("서비스 시간", _일정문구(공고).replace(" / ", "\n") + (f"\n{공고['일정비고']}" if 공고["일정비고"] else "")
          + (f"\n월 {공고['월시간']}시간" if 공고["월시간"] else "")),
         ("자차", "운행 필요" if 공고["자차필요"] == "필요" else "")]
    행 = "".join(f"<tr><th>{k}</th><td>{html.escape(v).replace(chr(10), '<br>')}</td></tr>" for k, v in 줄 if v)
    문구 = (f"<div class='gg-note'>{html.escape(공고['내용']).replace(chr(10), '<br>')}</div>" if 공고["내용"] else "")
    st.markdown("<style>.gg{border:1px solid #dee2e6;border-radius:10px;padding:14px 16px;margin-bottom:10px;}"
                ".gg-t{font-weight:700;font-size:16px;margin-bottom:8px;}"
                ".gg table{border-collapse:collapse;width:100%;border:none;}"
                ".gg th,.gg td{border:none;padding:5px 0;vertical-align:top;font-size:15px;text-align:left;}"
                ".gg th{color:#868e96;font-weight:400;width:88px;white-space:nowrap;}.gg td{word-break:keep-all;}"
                ".gg-note{margin-top:8px;padding-top:8px;border-top:1px solid #f1f3f5;color:#495057;font-size:14px;}</style>"
                f"<div class='gg'><div class='gg-t'>활동지원사 구인 안내</div><table>{행}</table>{문구}</div>", unsafe_allow_html=True)
elif 공고번호:
    st.caption("공고 정보 확인 불가")

if 공고:
    확인 = st.checkbox(R("구인 안내 확인"))
    표시("공고 내용 확인", not 확인, "확인 필요")
st.markdown("<div style='text-align:right;font-size:12.5px;color:#868e96;'><span style='color:#e03131;'>*</span> 필수 입력</div>",
            unsafe_allow_html=True)
st.markdown("#### 인적사항")
c1, c2 = st.columns(2)
with c1:
    이름 = st.text_input(R("이름"), max_chars=20)
    표시("이름", not 이름.strip())
with c2:
    출생 = st.selectbox(R("출생연도"), list(range(datetime.date.today().year - 18, 1939, -1)), index=None, placeholder="선택")
    표시("출생연도", not 출생, "선택 필요")
c1, c2 = st.columns(2)
with c1:
    성별 = st.radio(R("성별"), ["여", "남"], horizontal=True, index=None)
    표시("성별", not 성별, "선택 필요")
with c2:
    연락처 = st.text_input(R("연락처"), placeholder="010-0000-0000", max_chars=13)
    표시("연락처", not _phone(연락처), "010-0000-0000 형식 입력" if 연락처.strip() else "입력 필요")
c1, c2 = st.columns(2)
with c1:
    구 = st.selectbox(R("거주지역"), 지역, index=None, placeholder="선택")
    표시("거주지역", not 구, "선택 필요")
동 = c2.text_input("동 (선택)", max_chars=20)

st.markdown("#### 자격사항")
구분 = st.radio(R("구분"), ["신입", "경력"], horizontal=True, index=None)
표시("구분", not 구분, "선택 필요")
경력, 실습 = "", ""
if 구분 == "경력":
    c1, c2 = st.columns(2)
    년 = c1.number_input("경력 (년)", 0, 40, 0)
    월 = c2.number_input("경력 (개월)", 0, 11, 0)
    경력 = f"{년}년 {월}개월"
elif 구분 == "신입":
    실습 = st.radio(R("실습 이수 여부"), ["이수", "미이수"], horizontal=True, index=None) or ""
    표시("실습 이수 여부", not 실습, "선택 필요")
이중 = st.radio(R("타 기관 근무 (이중근로)"), ["없음", "있음"], horizontal=True, index=None)
표시("이중근로", not 이중, "선택 필요")
이중시간 = st.number_input("타 기관 월 근무시간", 0, 300, 0) if 이중 == "있음" else 0

st.markdown("#### 근무 희망")
공고시간 = _공고슬롯(공고) if 공고 else []
동일 = bool(공고시간) and st.checkbox("이용자 요청 시간과 동일한 시간대에 근무 가능", key="same")
if 동일:
    st.markdown(" · ".join(_슬롯문구(공고시간)).replace("~", "\\~"))
    가능 = list(공고시간)
else:
    가능 = _시간입력()
표시("가능 시간", not 가능, "요일·시간 선택 필요")
시간상세 = st.text_input("시간 비고 (선택)", max_chars=50)
자차 = st.radio(R("자차 운행"), ["가능", "불가"], horizontal=True, index=None)
표시("자차 운행", not 자차, "선택 필요")
기타 = st.text_area("기타 사항 (선택)", max_chars=500, height=90)

st.markdown("#### 개인정보 수집·이용 동의")
st.caption(f"수집 항목: 이름, 출생연도, 성별, 연락처, 거주지역, 자격·근무 희망 사항 · 이용 목적: 활동지원 이용자 매칭 및 연락 · "
           f"보유 기간: 접수일로부터 6개월 (기간 경과 후 파기) · 동의를 거부할 수 있으며, 거부 시 지원 접수 불가 · 수집 기관: {ORG or '-'}")
동의 = st.checkbox(R("개인정보 수집·이용 동의"))
표시("개인정보 동의", not 동의, "동의 필요")

if 시도 and 현재빠짐:
    st.error("미입력 항목: " + ", ".join(현재빠짐))
if st.button("제출", type="primary", use_container_width=True):
    전화 = _phone(연락처)
    빠짐 = [n for n, v in (("이름", 이름.strip()), ("출생연도", 출생), ("성별", 성별), ("연락처", 전화), ("거주지역", 구),
                           ("구분", 구분), ("이중근로", 이중), ("가능 시간", 가능), ("자차 운행", 자차)) if not v]
    if 구분 == "신입" and not 실습:
        빠짐.append("실습 이수 여부")
    if 공고 and not 확인:
        빠짐.append("공고 내용 확인")
    if not 동의:
        빠짐.append("개인정보 동의")
    if 빠짐:
        st.session_state["tried"] = True
        st.rerun()
    else:
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
        가능 = sorted(set(가능), key=lambda x: (요일.index(x[0]), x[1]))
        시간들 = {(a, b) for _, a, b in 가능}
        if len(시간들) == 1:
            a, b = next(iter(시간들))
            가능시간대 = f"{a}~{b}" + (" (익일)" if b <= a else "")
        else:
            가능시간대 = ", ".join(f"{d} {a}~{b}" for d, a, b in 가능)
        가능요일 = ",".join(d for d in 요일 if d in {x[0] for x in 가능})
        비고 = ("공고 시간 동일" + (" / " if 시간상세.strip() else "") if 동일 else "") + 시간상세.strip()
        row = [now, "공고" if 공고번호 else "상시", 공고번호, 이름.strip(), str(출생), 성별, 전화,
               f"{구} {동.strip()}".strip(), 구분, 경력, 실습, 이중, str(이중시간) if 이중 == "있음" else "",
               가능요일, 가능시간대, 비고, "", 자차, 기타.strip(),
               now, "접수", "", "", ""]
        try:
            with st.spinner("제출 중"):
                _ws().append_row(row, value_input_option="RAW")
            st.session_state["apply_done"] = True
            st.rerun()
        except Exception as e:
            st.error(f"제출 오류 · 잠시 후 다시 시도 ({type(e).__name__})")
