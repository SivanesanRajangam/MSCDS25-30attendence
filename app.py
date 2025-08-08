import streamlit as st
import pandas as pd
from datetime import datetime
from pymongo import MongoClient
import pytz

# ✅ Set page config first
st.set_page_config("Class Attendance Tracker", layout="wide")

# ✅ MongoDB Setup
client = MongoClient(st.secrets["mongodb"]["uri"])
db = client["attendance_db"]
attendance_col = db["attendance"]

# ✅ Load students.csv from disk
@st.cache_data
def load_students():
    return pd.read_csv("Attendence.csv")

students_df = load_students()

# ✅ Get IST date and time
def get_ist_date():
    ist = pytz.timezone("Asia/Kolkata")
    now = datetime.now(ist)
    return now.strftime("%Y-%m-%d"), now.time()

# ✅ Class hour slots
attendance_slots = {
    1: ("09:00", "09:50"),
    2: ("09:50", "10:40"),
    3: ("11:00", "11:50"),
    4: ("11:50", "12:40"),
    5: ("13:40", "14:30"),
    6: ("14:30", "15:20"),
    7: ("15:20", "16:10"),
    8: ("16:10", "17:00"),
}

# ✅ Determine current hour slot
def get_current_hour_slot(current_time):
    for hour, (start_str, end_str) in attendance_slots.items():
        start = datetime.strptime(start_str, "%H:%M").time()
        end = datetime.strptime(end_str, "%H:%M").time()
        if start <= current_time <= end:
            return hour
    return None

# ✅ Save attendance to MongoDB
def mark_attendance(student_id, hour, status, date):
    attendance_col.update_one(
        {"student_id": student_id, "date": date},
        {"$set": {f"hour_{hour}": status}},
        upsert=True
    )

# ✅ Get attendance for date
def get_attendance_by_date(date):
    records = list(attendance_col.find({"date": date}))
    return pd.DataFrame(records)

# ✅ Sidebar navigation
st.sidebar.title("📚 Attendance App")
page = st.sidebar.radio("Navigation", ["Staff Dashboard", "Hour-wise Attendance", "Mark Manual Attendance"])

today_str, current_time = get_ist_date()

# ✅ Password protection logic
PROTECTED_PAGES = ["Hour-wise Attendance", "Mark Manual Attendance"]
CORRECT_PASSWORD = st.secrets["auth"]["attendance_password"]

if "authenticated" not in st.session_state:
    st.session_state.authenticated = {}

if page in PROTECTED_PAGES and not st.session_state.authenticated.get(page):
    st.warning("🔐 This page is password protected.")
    password = st.text_input("Enter Password", type="password")
    if password == CORRECT_PASSWORD:
        st.success("✅ Access granted.")
        st.session_state.authenticated[page] = True
    else:
        st.stop()

# =====================
# 📊 Page 1: Dashboard
# =====================
if page == "Staff Dashboard":
    st.title("📊 Staff Dashboard")

    date_selected = st.sidebar.date_input("Select a date", value=datetime.strptime(today_str, "%Y-%m-%d"))
    date_str = date_selected.strftime("%Y-%m-%d")

    data = get_attendance_by_date(date_str)

    if data.empty:
        st.info("No attendance data for this date.")
    else:
        merged = pd.merge(students_df, data, on="student_id", how="left")

        for i in range(1, 9):
            col = f"hour_{i}"
            if col not in merged.columns:
                merged[col] = "Pending"
            else:
                merged[col] = merged[col].fillna("Pending")

        hourly_columns = [f"hour_{i}" for i in range(1, 9)]

        st.subheader("📈 Summary Metrics")

        min_absent = float('inf')
        best_hour = None

        for col in hourly_columns:
            absent_count = (merged[col] == "A").sum()
            if absent_count < min_absent:
                min_absent = absent_count
                best_hour = col

        total_students = len(merged)

        if best_hour:
            total_absent = (merged[best_hour] == "A").sum()
            total_present = total_students - total_absent
            attendance_percent = (total_present / total_students) * 100 if total_students else 0
        else:
            total_present = total_absent = attendance_percent = 0

        col1, col2, col3 = st.columns(3)
        col1.metric("👥 Total Students", total_students)
        col2.metric("✅ Present Marked", total_present)
        col3.metric("❌ Absent", total_absent)

        st.subheader("📋 Detailed Attendance Table")

        def color_cells(val):
            if val == "P":
                return "background-color: #d4edda;color: black;"
            elif val == "A":
                return "background-color: #f8d7da;color: black;"
            elif val == "Pending":
                return "background-color: #fff3cd;color: black;"
            else:
                return ""

        styled_df = merged[["student_id", "name"] + hourly_columns].style.map(color_cells, subset=hourly_columns)
        st.dataframe(styled_df, use_container_width=True)

# =========================
# ⏰ Page 2: Hour-wise Entry
# =========================
elif page == "Hour-wise Attendance":
    st.title("⏰ Hour-wise Attendance Entry")

    hour = get_current_hour_slot(current_time)

    if hour is None:
        st.warning("It is currently outside class hours.")
    else:
        st.caption(f"Current Hour: {hour} ({attendance_slots[hour][0]} - {attendance_slots[hour][1]})")

        existing_data = get_attendance_by_date(today_str)
        previous_hour = hour - 1
        prev_hour_map = {}

        if previous_hour >= 1:
            for _, row in existing_data.iterrows():
                prev_hour_map[row["student_id"]] = row.get(f"hour_{previous_hour}", None)

        for _, row in students_df.iterrows():
            prev = prev_hour_map.get(row["student_id"], None)
            default = True if prev != "A" else False
            is_checked = st.checkbox(f"{row['student_id']} - {row['name']}", value=default, key=f"{row['student_id']}_live")
            status = "P" if is_checked else "A"
            mark_attendance(row['student_id'], hour, status, today_str)

        st.success(f"✅ Attendance for hour {hour} saved.")

# ==========================
# 📝 Page 3: Manual Entry
# ==========================
elif page == "Mark Manual Attendance":
    st.title("📝 Manual Attendance Entry")

    manual_date = st.date_input("Select Date", value=datetime.strptime(today_str, "%Y-%m-%d"))
    manual_date_str = manual_date.strftime("%Y-%m-%d")

    selected_hour = st.selectbox("Select Hour", list(attendance_slots.keys()), format_func=lambda x: f"{x} ({attendance_slots[x][0]} - {attendance_slots[x][1]})")

    existing_data = get_attendance_by_date(manual_date_str)
    existing_dict = {row['student_id']: row for _, row in existing_data.iterrows()}
    previous_hour = selected_hour - 1

    st.subheader(f"Hour {selected_hour} - {attendance_slots[selected_hour][0]} to {attendance_slots[selected_hour][1]}")

    attendance_inputs = {}
    for _, row in students_df.iterrows():
        sid = row['student_id']
        label = f"{sid} - {row['name']}"

        prev_status = None
        if previous_hour >= 1 and sid in existing_dict:
            prev_status = existing_dict[sid].get(f"hour_{previous_hour}", None)

        default = True if prev_status != "A" else False
        checkbox = st.checkbox(label, value=default, key=f"{sid}_manual_{selected_hour}")
        attendance_inputs[sid] = "P" if checkbox else "A"

    if st.button("📥 Submit Attendance"):
        for student_id, status in attendance_inputs.items():
            mark_attendance(student_id, selected_hour, status, manual_date_str)
        st.success("✅ Attendance updated.")

