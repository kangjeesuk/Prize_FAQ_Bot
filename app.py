import pandas as pd
import streamlit as st
from rapidfuzz import fuzz
import uuid
from datetime import datetime
import csv
import os


# =========================
# 기본 설정
# =========================

st.set_page_config(page_title="Prize FAQ Bot", page_icon="🔍")

LOG_FILE = "faq_event_log.csv"
FAQ_FILE = "faq.csv"

# app.py가 있는 폴더 기준 경로
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


# =========================
# UTM / 세션 ID 설정
# =========================

def get_query_param(name, default=""):
    try:
        value = st.query_params.get(name, default)
        if isinstance(value, list):
            return value[0] if value else default
        return value
    except Exception:
        return default


utm_source = get_query_param("utm_source", "direct")
utm_medium = get_query_param("utm_medium", "none")
utm_campaign = get_query_param("utm_campaign", "none")
utm_content = get_query_param("utm_content", "none")
debug_mode = get_query_param("debug", "0")


if "session_id" not in st.session_state:
    st.session_state["session_id"] = str(uuid.uuid4())


# =========================
# CSV 로그 기록 함수
# =========================

def log_event(event_name, properties=None):
    if properties is None:
        properties = {}

    base_data = {
        "timestamp": datetime.now().isoformat(),
        "session_id": st.session_state.get("session_id", ""),
        "event_name": event_name,
        "utm_source": utm_source,
        "utm_medium": utm_medium,
        "utm_campaign": utm_campaign,
        "utm_content": utm_content,
    }

    base_data.update(properties)

    fieldnames = [
        "timestamp",
        "session_id",
        "event_name",
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_content",
        "language",
        "query",
        "recommended_question",
        "recommended_category",
        "recommended_score",
        "clicked_question",
        "clicked_category",
        "clicked_score",
        "feedback",
        "link_url",
    ]

    for field in fieldnames:
        if field not in base_data:
            base_data[field] = ""

    file_exists = os.path.isfile(LOG_FILE)

    try:
        with open(LOG_FILE, mode="a", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)

            if not file_exists:
                writer.writeheader()

            writer.writerow({field: base_data.get(field, "") for field in fieldnames})
    except Exception:
        pass


# =========================
# 방문 로그 1회 기록
# =========================

if "visit_logged" not in st.session_state:
    log_event("visit_faq_bot")
    st.session_state["visit_logged"] = True


# =========================
# UI 시작
# =========================

st.title("🔍 Prize FAQ Bot")
st.caption("😊 무엇을 도와드릴까요? / How can I help you?")

st.info("본 FAQ는 공통 안내를 기준으로 제공됩니다. 대회별 세부 요강은 각 대회 상세페이지에서 확인해 주세요.")

lang = st.radio("Language / 언어", ["한국어", "English"], horizontal=True)


# 언어 변경 로그
if "last_lang" not in st.session_state:
    st.session_state["last_lang"] = None

if lang != st.session_state["last_lang"]:
    log_event("select_language", {"language": lang})
    st.session_state["last_lang"] = lang


# =========================
# FAQ 데이터 로드
# =========================

@st.cache_data
def load_faq(path=FAQ_FILE):
    faq_path = os.path.join(BASE_DIR, path)

    if not os.path.exists(faq_path):
        st.error(f"FAQ 파일을 찾을 수 없습니다: {faq_path}")
        st.stop()

    try:
        df = pd.read_csv(
            faq_path,
            encoding="utf-8-sig",
            engine="python",
            quotechar='"'
        ).fillna("")
    except UnicodeDecodeError:
        try:
            df = pd.read_csv(
                faq_path,
                encoding="cp949",
                engine="python",
                quotechar='"'
            ).fillna("")
        except UnicodeDecodeError:
            df = pd.read_csv(
                faq_path,
                encoding="utf-16",
                engine="python",
                quotechar='"'
            ).fillna("")
    except pd.errors.ParserError:
        st.error("CSV 구조를 읽는 중 오류가 발생했습니다. 구글시트에서 CSV로 다시 다운로드한 뒤 faq.csv로 업로드해 주세요.")
        st.stop()

    required_columns = [
        "question_ko",
        "answer_ko",
        "keyword_ko",
        "category_ko",
        "question_en",
        "answer_en",
        "keyword_en",
        "category_en",
        "link",
        "image",
    ]

    for col in required_columns:
        if col not in df.columns:
            df[col] = ""

    df["search_text"] = (
        df["question_ko"].astype(str) + " " +
        df["keyword_ko"].astype(str) + " " +
        df["category_ko"].astype(str) + " " +
        df["question_en"].astype(str) + " " +
        df["keyword_en"].astype(str) + " " +
        df["category_en"].astype(str)
    ).str.lower()

    return df


# =========================
# 추천 점수 계산
# =========================

def score_row(query, row, question_col, category_col):
    q = str(query).strip().lower()

    question = str(row.get(question_col, "")).lower()
    category = str(row.get(category_col, "")).lower()

    keyword_ko = str(row.get("keyword_ko", "")).lower()
    keyword_en = str(row.get("keyword_en", "")).lower()
    keywords = keyword_ko + " " + keyword_en

    search_text = str(row.get("search_text", "")).lower()

    # 1순위: 키워드에 검색어가 정확히 포함된 경우
    if q and q in keywords:
        return 120

    # 2순위: 질문에 검색어가 포함된 경우
    if q and q in question:
        return 110

    # 3순위: 카테고리에 검색어가 포함된 경우
    if q and q in category:
        return 100

    # 4순위: 일반 유사도 계산
    return fuzz.partial_ratio(q, search_text)


def display_score(score_value):
    try:
        return min(int(score_value), 100)
    except Exception:
        return score_value


# =========================
# 답변 + 이미지 + 링크 표시 함수
# =========================

def show_answer_block(answer, image_path, link, link_text, empty_answer_text):
    if answer:
        st.markdown(str(answer).replace("\n", "  \n"))
    else:
        st.write(empty_answer_text)

    if image_path:
        image_path = str(image_path).strip()

        if image_path:
            if image_path.startswith("http"):
                final_image_path = image_path
                file_exists = True
            else:
                final_image_path = os.path.join(BASE_DIR, image_path)
                file_exists = os.path.exists(final_image_path)

            if debug_mode == "1":
                st.write("이미지 경로:", final_image_path)
                st.write("파일 존재 여부:", file_exists)

            if file_exists:
                try:
                    st.image(final_image_path, use_container_width=True)
                except Exception as e:
                    st.warning(f"이미지를 불러올 수 없습니다: {final_image_path}")
                    if debug_mode == "1":
                        st.write(e)
            else:
                if debug_mode == "1":
                    st.warning(f"이미지 파일을 찾을 수 없습니다: {final_image_path}")

    if link:
        link = str(link).strip()
        if link:
            if link.startswith("http"):
                st.markdown(f"{link_text}: [{link}]({link})")
            else:
                st.markdown(f"{link_text}: {link}")


df = load_faq()


# =========================
# 언어별 문구
# =========================

if lang == "한국어":
    question_col = "question_ko"
    answer_col = "answer_ko"
    category_col = "category_ko"

    input_label = "간단한 키워드를 입력해주세요"
    placeholder = "예: 음원, 환불, 신청접수 등"

    recommended_title = "✅ 추천 답변"
    related_title = "🔎 관련 FAQ Top 3"
    helpful_title = "이 답이 도움이 되었나요?"

    yes_text = "👍 예, 해결됐어요"
    no_text = "👎 아니오, 해결 안 됐어요"
    success_text = "좋습니다! 다음에도 질문 주세요."

    contact_text = "필요하면 아래 경로로 바로 연결하세요:"
    website_text = "🌐 프라이즈 웹사이트 바로가기"
    email_text = "📧 프라이즈 이메일 문의"

    download_title = "📲 앱 다운로드"
    appstore_text = "🍎 App Store"
    googleplay_text = "▶️ Google Play"

    category_text = "카테고리"
    link_text = "관련 링크"

    no_match_text = "정확히 일치하는 FAQ를 찾지 못했어요. 다른 표현으로 다시 질문해 주세요."
    empty_answer_text = "(답변이 비어 있습니다. CSV를 확인해주세요.)"

else:
    question_col = "question_en"
    answer_col = "answer_en"
    category_col = "category_en"

    input_label = "Please enter a simple keyword"
    placeholder = "Ex: Parking, refund, registration etc."

    recommended_title = "✅ Recommended Answer"
    related_title = "🔎 Related FAQ Top 3"
    helpful_title = "Was this answer helpful?"

    yes_text = "👍 Yes, it helped"
    no_text = "👎 No, I still need help"
    success_text = "Great! Feel free to ask another question."

    contact_text = "If needed, please use one of the links below:"
    website_text = "🌐 Go to PRIZE website"
    email_text = "📧 PRIZE email support"

    download_title = "📲 App Download"
    appstore_text = "🍎 App Store"
    googleplay_text = "▶️ Google Play"

    category_text = "Category"
    link_text = "Related link"

    no_match_text = "I couldn't find a closely matching FAQ. Please try asking in a different way."
    empty_answer_text = "(The answer is empty. Please check the CSV file.)"


# =========================
# 검색 입력
# =========================

query = st.text_input(input_label, placeholder=placeholder)


if query:
    if "last_logged_query" not in st.session_state:
        st.session_state["last_logged_query"] = ""

    if query != st.session_state["last_logged_query"]:
        log_event(
            "search_faq",
            {
                "language": lang,
                "query": query,
            }
        )
        st.session_state["last_logged_query"] = query

    df2 = df.copy()

    df2["score"] = df2.apply(
        lambda row: score_row(query, row, question_col, category_col),
        axis=1
    )

    top = df2.sort_values("score", ascending=False).head(3)
    best = top.iloc[0]
    confidence = int(best["score"])

    best_question = best.get(question_col, "")
    best_category = best.get(category_col, "")
    best_answer = best.get(answer_col, "")
    best_link = best.get("link", "")
    best_image = best.get("image", "")

    current_recommendation_key = f"{query}_{best_question}_{confidence}"

    if "last_recommendation_key" not in st.session_state:
        st.session_state["last_recommendation_key"] = ""

    if current_recommendation_key != st.session_state["last_recommendation_key"]:
        log_event(
            "show_recommended_answer",
            {
                "language": lang,
                "query": query,
                "recommended_question": best_question,
                "recommended_category": best_category,
                "recommended_score": display_score(confidence),
            }
        )
        st.session_state["last_recommendation_key"] = current_recommendation_key

    st.subheader(recommended_title)

    if confidence < 60:
        st.warning(no_match_text)

        log_event(
            "low_confidence_result",
            {
                "language": lang,
                "query": query,
                "recommended_question": best_question,
                "recommended_category": best_category,
                "recommended_score": display_score(confidence),
            }
        )

    else:
        show_answer_block(
            best_answer,
            best_image,
            best_link,
            link_text,
            empty_answer_text
        )

        if best_category:
            st.caption(f"{category_text}: {best_category}")

    st.subheader(related_title)

    for i, (_, row) in enumerate(top.iterrows(), start=1):
        question = row.get(question_col, "")
        answer = row.get(answer_col, "")
        category = row.get(category_col, "")
        score_value = row.get("score", "")
        link = row.get("link", "")
        image_path = row.get("image", "")

        if lang == "한국어":
            expander_title = f"{i}) {question}  (점수 {display_score(score_value)})"
            view_button_text = "이 답변 보기"
        else:
            expander_title = f"{i}) {question}  (Score {display_score(score_value)})"
            view_button_text = "View this answer"

        with st.expander(expander_title):
            if st.button(
                view_button_text,
                key=f"view_answer_{i}_{question}"
            ):
                log_event(
                    "view_related_answer",
                    {
                        "language": lang,
                        "query": query,
                        "clicked_question": question,
                        "clicked_category": category,
                        "clicked_score": display_score(score_value),
                    }
                )

                st.session_state[f"show_answer_{i}_{question}"] = True

            if st.session_state.get(f"show_answer_{i}_{question}", False):
                show_answer_block(
                    answer,
                    image_path,
                    link,
                    link_text,
                    empty_answer_text
                )

                if category:
                    st.write(f"{category_text}: {category}")

    st.divider()
    st.subheader(helpful_title)

    col1, col2 = st.columns(2)

    with col1:
        if st.button(yes_text):
            log_event(
                "feedback_helpful",
                {
                    "language": lang,
                    "query": query,
                    "recommended_question": best_question,
                    "recommended_category": best_category,
                    "recommended_score": display_score(confidence),
                    "feedback": "yes",
                }
            )
            st.success(success_text)

    with col2:
        if st.button(no_text):
            log_event(
                "feedback_not_helpful",
                {
                    "language": lang,
                    "query": query,
                    "recommended_question": best_question,
                    "recommended_category": best_category,
                    "recommended_score": display_score(confidence),
                    "feedback": "no",
                }
            )

            st.write(contact_text)

            st.markdown(f"- [{website_text}](https://prize.town/)")
            st.markdown(f"- {email_text}: info_prize@prompt.town")

            st.markdown(f"### {download_title}")

            app_col1, app_col2 = st.columns(2)

            with app_col1:
                st.link_button(
                    appstore_text,
                    "https://apps.apple.com/kr/app/%ED%94%84%EB%9D%BC%EC%9D%B4%EC%A6%88/id6756865521",
                    use_container_width=True
                )

            with app_col2:
                st.link_button(
                    googleplay_text,
                    "https://play.google.com/store/apps/details?id=com.prompttown.prize&pli=1",
                    use_container_width=True
                )


# =========================
# 관리자용 로그 다운로드 / 초기화
# =========================

admin_mode = get_query_param("admin", "0")

if admin_mode == "1":
    st.divider()
    st.subheader("관리자 로그 관리")

    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "rb") as file:
            st.download_button(
                label="FAQ 로그 CSV 다운로드",
                data=file,
                file_name="faq_event_log.csv",
                mime="text/csv"
            )

        if st.button("로그 초기화"):
            os.remove(LOG_FILE)
            st.success("로그가 초기화되었습니다.")
            st.rerun()

    else:
        st.info("아직 기록된 로그가 없습니다.")