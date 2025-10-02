import argparse
import json
import csv
import copy
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


Day = str
SlotIndex = int


@dataclass
class Lecture:
    name: str
    hours_per_week: int


@dataclass
class Teacher:
    name: str
    can_teach: List[str]
    unavailable: Dict[Day, List[SlotIndex]]
    min_sessions: int = 0
    max_mandatory_hours: int = 999  # Default high value if not specified


@dataclass
class Session:
    lecture: str
    length: int  # 1 or 2


def split_hours_into_sessions(hours: int) -> List[Session]:
    if hours <= 0:
        return []
    if hours == 1:
        return [Session(lecture="", length=1)]
    sessions: List[Session] = []
    if hours % 2 == 1:
        sessions.append(Session(lecture="", length=1))
        hours -= 1
    for _ in range(hours // 2):
        sessions.append(Session(lecture="", length=2))
    return sessions


def build_sessions(lectures: List[Lecture]) -> List[Session]:
    result: List[Session] = []
    for lec in lectures:
        parts = split_hours_into_sessions(lec.hours_per_week)
        for p in parts:
            result.append(Session(lecture=lec.name, length=p.length))
    # Heuristic: place longer sessions first to reduce fragmentation
    result.sort(key=lambda s: (-s.length, s.lecture))
    return result


def is_teacher_available(teacher: Teacher, day: Day, start_slot: int, length: int) -> bool:
    unavailable_slots = set(teacher.unavailable.get(day, []))
    for offset in range(length):
        if (start_slot + offset) in unavailable_slots:
            return False
    return True


def schedule_many(
    days: List[Day],
    slots_per_day: int,
    lectures: List[Lecture],
    teachers: List[Teacher],
    max_plans: int,
    allow_extra: bool,
    shortage_overrides: Dict[str, List[str]],
    preferred_teachers: Dict[str, str],
) -> List[Dict[str, Dict[int, Dict[str, str]]]]:
    # Feasibility pre-checks
    total_capacity = len(days) * slots_per_day
    total_hours = sum(l.hours_per_week for l in lectures)
    if total_hours > total_capacity:
        # Infeasible: not enough slots in the week
        return []

    # Each lecture can appear at most once per day. Number of blocks for a lecture is:
    # hours == 1 -> 1 block; even h -> h/2 blocks; odd h >=3 -> 1 + (h-1)/2 blocks
    for lec in lectures:
        h = lec.hours_per_week
        blocks = 1 if h == 1 else ((h // 2) if h % 2 == 0 else (1 + (h - 1) // 2))
        if blocks > len(days):
            return []

    # Check preferred teachers exist and can teach their assigned lectures (only if specified)
    name_to_teacher: Dict[str, Teacher] = {t.name: t for t in teachers}
    for lecture_name, preferred_teacher_name in preferred_teachers.items():
        if preferred_teacher_name:  # Only check if a preferred teacher is actually specified
            if preferred_teacher_name not in name_to_teacher:
                return []  # Preferred teacher doesn't exist
            teacher = name_to_teacher[preferred_teacher_name]
            if lecture_name not in teacher.can_teach:
                return []  # Preferred teacher can't teach this lecture

    # Check max mandatory hours constraint (only for specified preferred teachers)
    teacher_hours: Dict[str, int] = {}
    for lec in lectures:
        preferred_teacher = preferred_teachers.get(lec.name)
        if preferred_teacher:  # Only check if a preferred teacher is actually specified
            teacher_hours[preferred_teacher] = teacher_hours.get(preferred_teacher, 0) + lec.hours_per_week
    for teacher_name, total_hours in teacher_hours.items():
        teacher = name_to_teacher[teacher_name]
        if total_hours > teacher.max_mandatory_hours:
            return []  # Teacher would exceed max mandatory hours

    sessions = build_sessions(lectures)
    # Randomization support: if caller wants randomized plans, they should set the global random seed before calling
    # Keep longer sessions first but shuffle within same length
    twos = [s for s in sessions if s.length == 2]
    ones = [s for s in sessions if s.length == 1]
    random.shuffle(twos)
    random.shuffle(ones)
    sessions = twos + ones

    # Base grid template
    grid: Dict[str, Dict[int, Dict[str, str]]] = {d: {} for d in days}
    lecture_on_day: Dict[Tuple[str, Day], bool] = {}

    # Precompute teachers by lecture, prioritize preferred teachers
    name_to_teacher: Dict[str, Teacher] = {t.name: t for t in teachers}
    teachers_for_lecture: Dict[str, List[Teacher]] = {}
    for t in teachers:
        teachers_for_lecture.setdefault(t.can_teach[0], []).append(t)
    if allow_extra:
        for lec, extra_names in shortage_overrides.items():
            for nm in extra_names:
                if nm in name_to_teacher:
                    # Under single-subject policy, only consider override if teacher's subject matches lec
                    t = name_to_teacher[nm]
                    if lec in t.can_teach:
                        teachers_for_lecture.setdefault(lec, []).append(t)
    
    # Use preferred teachers when specified, otherwise keep all available teachers
    for lecture_name in [lec.name for lec in lectures]:
        if lecture_name in preferred_teachers and preferred_teachers[lecture_name]:
            # Use only the preferred teacher for this lecture
            preferred_teacher_name = preferred_teachers[lecture_name]
            if preferred_teacher_name in name_to_teacher:
                preferred_teacher = name_to_teacher[preferred_teacher_name]
                if lecture_name in preferred_teacher.can_teach:
                    teachers_for_lecture[lecture_name] = [preferred_teacher]
        # If no preferred teacher specified or preferred teacher can't teach this lecture,
        # keep the existing list of available teachers

    # Build reverse mapping teacher -> lectures they can teach (considering overrides if allowed)
    teacher_to_lectures: Dict[str, set] = {t.name: set(t.can_teach) for t in teachers}
    # Under single-subject rule, overrides do not expand subjects

    # Precompute remaining-teachable-sessions table for pruning
    teacher_names: List[str] = [t.name for t in teachers]
    rem_teachable: List[Dict[str, int]] = [
        {name: 0 for name in teacher_names} for _ in range(len(sessions) + 1)
    ]
    # Start from end
    for i in range(len(sessions) - 1, -1, -1):
        # copy next
        rem_teachable[i] = rem_teachable[i + 1].copy()
        lec_name = sessions[i].lecture
        for name in teacher_names:
            if lec_name in teacher_to_lectures.get(name, set()):
                rem_teachable[i][name] += 1

    plans: List[Dict[str, Dict[int, Dict[str, str]]]] = []
    current_teacher_sessions: Dict[str, int] = {t.name: 0 for t in teachers}
    current_teacher_hours: Dict[str, int] = {t.name: 0 for t in teachers}
    teacher_assigned_subject: Dict[str, Optional[str]] = {t.name: None for t in teachers}
    lecture_assigned_teacher: Dict[str, Optional[str]] = {lec.name: None for lec in lectures}

    def backtrack(idx: int) -> None:
        if len(plans) >= max_plans:
            return
        if idx == len(sessions):
            # Validate min sessions constraint
            for t in teachers:
                if current_teacher_sessions[t.name] < t.min_sessions:
                    break
            else:
                plans.append(copy.deepcopy(grid))
            return
        sess = sessions[idx]
        lecture_name = sess.lecture
        possible_teachers = teachers_for_lecture.get(lecture_name, [])
        if not possible_teachers:
            return

        # Prune if even with all remaining teachable sessions, some teacher cannot reach min
        for t in teachers:
            if current_teacher_sessions[t.name] + rem_teachable[idx][t.name] < t.min_sessions:
                return

        # Try days in randomized order
        for day in random.sample(days, k=len(days)):
            if lecture_on_day.get((lecture_name, day), False):
                continue
            # Try start slots in randomized order
            start_candidates = list(range(0, slots_per_day - sess.length + 1))
            for start in random.sample(start_candidates, k=len(start_candidates)):
                # ensure empty for the whole block
                if any((start + o) in grid[day] for o in range(sess.length)):
                    continue

                # iterate teachers
                for teacher in random.sample(possible_teachers, k=len(possible_teachers)):
                    # Enforce single-subject per teacher across the whole plan
                    already = teacher_assigned_subject[teacher.name]
                    if already is not None and already != lecture_name:
                        continue
                    # Enforce one teacher per lecture across the whole plan
                    assigned_teacher = lecture_assigned_teacher[lecture_name]
                    if assigned_teacher is not None and assigned_teacher != teacher.name:
                        continue
                    if not is_teacher_available(teacher, day, start, sess.length):
                        continue
                    
                    # Check max mandatory hours constraint
                    if current_teacher_hours[teacher.name] + sess.length > teacher.max_mandatory_hours:
                        continue

                    for o in range(sess.length):
                        grid[day][start + o] = {"lecture": lecture_name, "teacher": teacher.name}
                    lecture_on_day[(lecture_name, day)] = True
                    current_teacher_sessions[teacher.name] += 1
                    current_teacher_hours[teacher.name] += sess.length
                    if teacher_assigned_subject[teacher.name] is None:
                        teacher_assigned_subject[teacher.name] = lecture_name
                    if lecture_assigned_teacher[lecture_name] is None:
                        lecture_assigned_teacher[lecture_name] = teacher.name

                    backtrack(idx + 1)

                    for o in range(sess.length):
                        del grid[day][start + o]
                    if not any(v.get("lecture") == lecture_name for v in grid[day].values()):
                        lecture_on_day[(lecture_name, day)] = False
                    current_teacher_sessions[teacher.name] -= 1
                    current_teacher_hours[teacher.name] -= sess.length
                    # If the teacher no longer has any sessions, release the subject binding
                    if current_teacher_sessions[teacher.name] == 0:
                        teacher_assigned_subject[teacher.name] = None
                    # If the lecture no longer has any sessions, release the teacher binding
                    if not any(v.get("lecture") == lecture_name for v in grid[day].values()):
                        lecture_assigned_teacher[lecture_name] = None

                if len(plans) >= max_plans:
                    return

    backtrack(0)
    return plans
    
def feasibility_issues(days: List[Day], slots_per_day: int, lectures: List[Lecture]) -> List[str]:
    issues: List[str] = []
    total_capacity = len(days) * slots_per_day
    total_hours = sum(l.hours_per_week for l in lectures)
    if total_hours > total_capacity:
        issues.append(
            f"Total hours {total_hours} exceed capacity {total_capacity} (days={len(days)} * slots={slots_per_day})."
        )
    for lec in lectures:
        h = lec.hours_per_week
        blocks = 1 if h == 1 else ((h // 2) if h % 2 == 0 else (1 + (h - 1) // 2))
        if blocks > len(days):
            issues.append(
                f"Lecture '{lec.name}' needs {blocks} day blocks (by split rule) but only {len(days)} days available."
            )
    return issues



def parse_config(path: str) -> Tuple[List[Day], int, List[Lecture], List[Teacher], Dict[str, List[str]], Dict[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    # Basic validations
    if not isinstance(data.get("days"), list) or not data["days"]:
        raise ValueError("Config 'days' must be a non-empty list of day names")
    if not isinstance(data.get("slots_per_day"), int) or data["slots_per_day"] <= 0:
        raise ValueError("Config 'slots_per_day' must be a positive integer")
    if not isinstance(data.get("lectures"), list) or not data["lectures"]:
        raise ValueError("Config 'lectures' must be a non-empty list")
    if not isinstance(data.get("teachers"), list) or not data["teachers"]:
        raise ValueError("Config 'teachers' must be a non-empty list")
    if data.get("shortage_overrides") is not None and not isinstance(data.get("shortage_overrides"), dict):
        raise ValueError("Config 'shortage_overrides' must be an object mapping lecture->teachers")

    days: List[str] = data["days"]
    slots_per_day: int = int(data["slots_per_day"])
    lectures = [
        Lecture(
            name=str(l["name"]),
            hours_per_week=int(l["hours_per_week"]),
        )
        for l in data["lectures"]
    ]
    teachers: List[Teacher] = []
    for t in data["teachers"]:
        unavailable = {day: [int(s) for s in slots] for day, slots in t.get("unavailable", {}).items()}
        min_sessions = int(t.get("min_sessions", 0))
        max_mandatory_hours = int(t.get("max_mandatory_hours", 999))
        teachers.append(Teacher(name=t["name"], can_teach=list(t["can_teach"]), unavailable=unavailable, min_sessions=min_sessions, max_mandatory_hours=max_mandatory_hours))
    shortage_overrides: Dict[str, List[str]] = {k: list(v) for k, v in (data.get("shortage_overrides", {}) or {}).items()}
    preferred_teachers: Dict[str, str] = {k: str(v) for k, v in (data.get("preferred_teachers", {}) or {}).items()}
    return days, slots_per_day, lectures, teachers, shortage_overrides, preferred_teachers


def pretty_print(grid: Dict[str, Dict[int, Dict[str, str]]], days: List[str], slots_per_day: int) -> str:
    # Build table header
    lines: List[str] = []
    header = ["Slot"] + days
    widths = [max(len(h), 4) for h in header]

    # Compute column widths
    cells: List[List[str]] = []
    for slot in range(slots_per_day):
        row = [str(slot)]
        for day in days:
            if slot in grid[day]:
                a = grid[day][slot]
                row.append(f"{a['lecture']}\n({a['teacher']})")
            else:
                row.append("")
        cells.append(row)
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def fmt_row(row: List[str]) -> str:
        return " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row))

    lines.append(fmt_row(header))
    lines.append("-+-".join("-" * w for w in widths))
    for row in cells:
        lines.append(fmt_row(row))
    return "\n".join(lines)


def export_csv(
    grid: Dict[str, Dict[int, Dict[str, str]]],
    days: List[str],
    slots_per_day: int,
    csv_path: str,
) -> None:
    # Matrix layout: header [Slot, *days], cells have "Lecture (Teacher)" or empty
    header = ["Slot"] + days
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for slot in range(slots_per_day):
            row: List[str] = [str(slot)]
            for day in days:
                if slot in grid[day]:
                    a = grid[day][slot]
                    row.append(f"{a['lecture']} ({a['teacher']})")
                else:
                    row.append("")
            writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description="Weekly lesson scheduler")
    parser.add_argument("--config", required=True, help="Path to JSON config")
    parser.add_argument("--pretty", action="store_true", help="Print a pretty table")
    parser.add_argument("--csv-out", help="Write schedule matrix to CSV at given path")
    parser.add_argument("--csv-prefix", help="When generating multiple plans, write CSVs with this prefix")
    parser.add_argument("--max-plans", type=int, default=1, help="Generate up to this many distinct plans")
    parser.add_argument("--allow-extra", action="store_true", help="Allow shortage overrides to extend who can teach a lecture")
    parser.add_argument("--seed", type=int, help="Random seed to vary plan generation deterministically")
    args = parser.parse_args()

    days, slots_per_day, lectures, teachers, overrides, preferred = parse_config(args.config)
    # Quick feasibility diagnostics
    issues = feasibility_issues(days, slots_per_day, lectures)
    if issues:
        print("No feasible schedule: configuration issues detected:")
        for msg in issues:
            print(f"- {msg}")
        raise SystemExit(2)
    if args.seed is not None:
        random.seed(args.seed)
    plans = schedule_many(
        days=days,
        slots_per_day=slots_per_day,
        lectures=lectures,
        teachers=teachers,
        max_plans=max(1, args.max_plans),
        allow_extra=args.allow_extra,
        shortage_overrides=overrides,
        preferred_teachers=preferred,
    )
    if not plans:
        print("No feasible schedule found with given constraints.")
        raise SystemExit(2)

    if len(plans) == 1:
        grid = plans[0]
        print(json.dumps(grid, indent=2, ensure_ascii=False))
        if args.pretty:
            print()
            print(pretty_print(grid, days, slots_per_day))
        if args.csv_out:
            export_csv(grid, days, slots_per_day, args.csv_out)
            print(f"\nWrote CSV to: {args.csv_out}")
        if args.csv_prefix:
            export_csv(grid, days, slots_per_day, f"{args.csv_prefix}_plan1.csv")
            print(f"\nWrote CSV to: {args.csv_prefix}_plan1.csv")
    else:
        # Print as array of plans
        print(json.dumps(plans, indent=2, ensure_ascii=False))
        for idx, grid in enumerate(plans, start=1):
            if args.pretty:
                print()
                print(f"Plan {idx}")
                print(pretty_print(grid, days, slots_per_day))
            if args.csv_prefix:
                path = f"{args.csv_prefix}_plan{idx}.csv"
                export_csv(grid, days, slots_per_day, path)
                print(f"Wrote CSV to: {path}")


if __name__ == "__main__":
    main()
