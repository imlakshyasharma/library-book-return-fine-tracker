"""
Library Book Return & Fine Tracker
Course : Computational Thinking and Programming (2026CSAE100)

The program records books borrowed from a library, calculates the due date
for every loan, and calculates a rule-based fine when a book is returned late.

Data is stored in three CSV files (created automatically if missing):
    books.csv         - catalogue of books and number of copies
    members.csv       - registered library members
    transactions.csv  - every issue / return record with its fine
"""

import csv
import os
from datetime import date, datetime, timedelta

# ----------------------------------------------------------------------
# 1. CONSTANTS  (library rules are kept here so they are easy to change)
# ----------------------------------------------------------------------
BOOKS_FILE = "books.csv"
MEMBERS_FILE = "members.csv"
TXN_FILE = "transactions.csv"
REPORT_FILE = "library_report.txt"

BOOK_FIELDS = ["book_id", "title", "author", "category",
               "total_copies", "available_copies"]
MEMBER_FIELDS = ["member_id", "name", "member_type"]
TXN_FIELDS = ["txn_id", "member_id", "book_id", "issue_date", "due_date",
              "return_date", "fine", "fine_paid", "status"]

LOAN_DAYS = {"Student": 14, "Faculty": 30}      # loan period in days
BORROW_LIMIT = {"Student": 3, "Faculty": 5}     # max books at one time

# Fine slabs: (number of days in the slab, fine per day in Rs.)
# Days 1-7 late -> Rs.2/day, days 8-14 late -> Rs.5/day, day 15+ -> Rs.10/day
FINE_SLABS = [(7, 2), (7, 5), (None, 10)]
MAX_FINE = 500          # a single fine can never exceed this
BLOCK_LIMIT = 200       # unpaid fines at/above this block new borrowing


# ----------------------------------------------------------------------
# 2. FILE HANDLING
# ----------------------------------------------------------------------
def save_csv(filename, fields, rows):
    """Write a list of dictionaries to a CSV file."""
    try:
        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    except OSError:
        print("Error: could not write to", filename)


def load_csv(filename, fields):
    """Read a CSV file into a list of dictionaries (create it if missing)."""
    rows = []
    if not os.path.exists(filename):
        save_csv(filename, fields, rows)
        return rows
    try:
        with open(filename, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                rows.append(row)
    except OSError:
        print("Error: could not read", filename)
    return rows


# ----------------------------------------------------------------------
# 3. INPUT HELPERS  (every input is validated before it is used)
# ----------------------------------------------------------------------
def get_text(prompt):
    """Keep asking until the user types something non-empty."""
    while True:
        text = input(prompt).strip()
        if text:
            return text
        print("Input cannot be empty. Please try again.")


def get_positive_int(prompt):
    """Keep asking until the user types a whole number greater than 0."""
    while True:
        try:
            value = int(input(prompt).strip())
            if value > 0:
                return value
            print("Please enter a number greater than 0.")
        except ValueError:
            print("Invalid input. Please enter a whole number.")


def get_date(prompt):
    """Read a date as DD-MM-YYYY. Pressing Enter gives today's date."""
    while True:
        text = input(prompt + " (DD-MM-YYYY, Enter = today): ").strip()
        if text == "":
            return date.today()
        try:
            return datetime.strptime(text, "%d-%m-%Y").date()
        except ValueError:
            print("Invalid date. Use DD-MM-YYYY, e.g. 25-09-2026.")


def get_yes_no(prompt):
    while True:
        answer = input(prompt + " (y/n): ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Please type y or n.")


def fmt(d):
    """Show a stored ISO date (YYYY-MM-DD) as DD-MM-YYYY."""
    return date.fromisoformat(d).strftime("%d-%m-%Y")


# ----------------------------------------------------------------------
# 4. LOOK-UP HELPERS
# ----------------------------------------------------------------------
def find_by_id(rows, key, value):
    for row in rows:
        if row[key] == value:
            return row
    return None


def next_id(prefix, rows, key):
    """Create IDs like B011, M007, T012 from the existing records."""
    highest = 0
    for row in rows:
        number = int(row[key][len(prefix):])
        if number > highest:
            highest = number
    return prefix + str(highest + 1).zfill(3)


# ----------------------------------------------------------------------
# 5. COMPUTATIONAL FEATURE: DATE MANIPULATION + RULE-BASED PENALTY SCORING
# ----------------------------------------------------------------------
def calculate_due_date(issue_date, member_type):
    """Due date = issue date + loan period of the member type."""
    return issue_date + timedelta(days=LOAN_DAYS[member_type])


def calculate_fine(due_date, return_date):
    """
    Return (fine, days_late) using slab-wise fine rules.
    Example: 10 days late = 7 x Rs.2 + 3 x Rs.5 = Rs.29
    """
    days_late = (return_date - due_date).days
    if days_late <= 0:
        return 0, 0

    fine = 0
    remaining = days_late
    for slab_days, rate in FINE_SLABS:
        if slab_days is None:
            days_in_slab = remaining
        else:
            days_in_slab = min(remaining, slab_days)
        fine += days_in_slab * rate
        remaining -= days_in_slab
        if remaining == 0:
            break

    return min(fine, MAX_FINE), days_late


def get_overdue(txns, as_of):
    """All books still issued whose due date is before the given date."""
    overdue = []
    for t in txns:
        if t["status"] == "Issued" and date.fromisoformat(t["due_date"]) < as_of:
            overdue.append(t)
    return overdue


def count_issued(member_id, txns):
    count = 0
    for t in txns:
        if t["member_id"] == member_id and t["status"] == "Issued":
            count += 1
    return count


def unpaid_fine(member_id, txns):
    """Total of fines on returned books that are still unpaid."""
    total = 0
    for t in txns:
        if (t["member_id"] == member_id and t["status"] == "Returned"
                and t["fine_paid"] == "No"):
            total += int(t["fine"])
    return total


def member_score(member_id, txns, as_of):
    """
    Reliability score out of 100 (higher is better):
        -10 for every past late return
        -15 for every book that is overdue right now
        -1  for every Rs.10 of unpaid fine
    """
    late_returns = 0
    for t in txns:
        if (t["member_id"] == member_id and t["status"] == "Returned"
                and int(t["fine"]) > 0):
            late_returns += 1

    overdue_now = 0
    for t in get_overdue(txns, as_of):
        if t["member_id"] == member_id:
            overdue_now += 1

    score = 100 - 10 * late_returns - 15 * overdue_now \
        - unpaid_fine(member_id, txns) // 10
    return max(0, score)


def standing(score):
    if score >= 80:
        return "Good"
    if score >= 50:
        return "Warning"
    return "Poor"


def can_borrow(member, txns, issue_date):
    """Check the borrowing rules. Returns (allowed, reason)."""
    mid = member["member_id"]
    if unpaid_fine(mid, txns) >= BLOCK_LIMIT:
        return False, "unpaid fines are Rs.%d or more. Please pay first." % BLOCK_LIMIT
    for t in get_overdue(txns, issue_date):
        if t["member_id"] == mid:
            return False, "member has an overdue book. Return it first."
    if count_issued(mid, txns) >= BORROW_LIMIT[member["member_type"]]:
        return False, "borrow limit of %d books reached." % BORROW_LIMIT[member["member_type"]]
    return True, ""


# ----------------------------------------------------------------------
# 6. BOOK AND MEMBER FEATURES
# ----------------------------------------------------------------------
def add_book(books):
    print("\n--- Add Book ---")
    title = get_text("Title: ")
    author = get_text("Author: ")
    category = get_text("Category: ")
    copies = get_positive_int("Number of copies: ")
    book_id = next_id("B", books, "book_id")
    books.append({"book_id": book_id, "title": title, "author": author,
                  "category": category, "total_copies": str(copies),
                  "available_copies": str(copies)})
    save_csv(BOOKS_FILE, BOOK_FIELDS, books)
    print("Book added with ID", book_id)


def add_member(members):
    print("\n--- Register Member ---")
    name = get_text("Name: ")
    while True:
        mtype = get_text("Member type (Student/Faculty): ").title()
        if mtype in LOAN_DAYS:
            break
        print("Member type must be Student or Faculty.")
    member_id = next_id("M", members, "member_id")
    members.append({"member_id": member_id, "name": name, "member_type": mtype})
    save_csv(MEMBERS_FILE, MEMBER_FIELDS, members)
    print("Member registered with ID", member_id)


def view_books(books):
    print("\n--- Book Catalogue ---")
    if not books:
        print("No books in the catalogue.")
        return
    print("%-6s %-30s %-22s %-17s %s" % ("ID", "Title", "Author", "Category", "Avail"))
    for b in books:
        print("%-6s %-30s %-22s %-17s %s/%s" % (
            b["book_id"], b["title"][:29], b["author"][:21], b["category"][:16],
            b["available_copies"], b["total_copies"]))


def search_books(books):
    print("\n--- Search Books ---")
    word = get_text("Enter title, author or category keyword: ").lower()
    found = []
    for b in books:
        text = (b["title"] + " " + b["author"] + " " + b["category"]).lower()
        if word in text:
            found.append(b)
    if not found:
        print("No matching books found.")
    else:
        view_books(found)


# ----------------------------------------------------------------------
# 7. ISSUE AND RETURN
# ----------------------------------------------------------------------
def issue_book(books, members, txns):
    print("\n--- Issue Book ---")
    member = find_by_id(members, "member_id", get_text("Member ID: ").upper())
    if member is None:
        print("Member not found.")
        return
    book = find_by_id(books, "book_id", get_text("Book ID: ").upper())
    if book is None:
        print("Book not found.")
        return
    if int(book["available_copies"]) <= 0:
        print("Sorry, no copies of this book are available right now.")
        return
    for t in txns:
        if (t["member_id"] == member["member_id"] and
                t["book_id"] == book["book_id"] and t["status"] == "Issued"):
            print("This member already has a copy of this book.")
            return

    issue_date = get_date("Issue date")
    allowed, reason = can_borrow(member, txns, issue_date)
    if not allowed:
        print("Cannot issue book:", reason)
        return

    due_date = calculate_due_date(issue_date, member["member_type"])
    txns.append({"txn_id": next_id("T", txns, "txn_id"),
                 "member_id": member["member_id"], "book_id": book["book_id"],
                 "issue_date": issue_date.isoformat(),
                 "due_date": due_date.isoformat(), "return_date": "",
                 "fine": "0", "fine_paid": "NA", "status": "Issued"})
    book["available_copies"] = str(int(book["available_copies"]) - 1)
    save_csv(TXN_FILE, TXN_FIELDS, txns)
    save_csv(BOOKS_FILE, BOOK_FIELDS, books)
    print("Book issued. Due date:", due_date.strftime("%d-%m-%Y"))


def return_book(books, members, txns):
    print("\n--- Return Book ---")
    member_id = get_text("Member ID: ").upper()
    book_id = get_text("Book ID: ").upper()

    record = None
    for t in txns:
        if (t["member_id"] == member_id and t["book_id"] == book_id
                and t["status"] == "Issued"):
            record = t
            break
    if record is None:
        print("No active issue record found for this member and book.")
        return

    issue_date = date.fromisoformat(record["issue_date"])
    due_date = date.fromisoformat(record["due_date"])
    while True:
        return_date = get_date("Return date")
        if return_date >= issue_date:
            break
        print("Return date cannot be before the issue date (%s)."
              % issue_date.strftime("%d-%m-%Y"))

    fine, days_late = calculate_fine(due_date, return_date)
    record["return_date"] = return_date.isoformat()
    record["fine"] = str(fine)
    record["status"] = "Returned"
    record["fine_paid"] = "NA" if fine == 0 else "No"

    book = find_by_id(books, "book_id", book_id)
    if book is not None:
        book["available_copies"] = str(int(book["available_copies"]) + 1)

    if fine == 0:
        print("Book returned on time. No fine.")
    else:
        print("Book returned %d day(s) late. Fine = Rs.%d" % (days_late, fine))
        if get_yes_no("Is the fine being paid now?"):
            record["fine_paid"] = "Yes"
            print("Fine recorded as paid.")
    save_csv(TXN_FILE, TXN_FIELDS, txns)
    save_csv(BOOKS_FILE, BOOK_FIELDS, books)


def pay_fine(members, txns):
    print("\n--- Pay Fine ---")
    member_id = get_text("Member ID: ").upper()
    if find_by_id(members, "member_id", member_id) is None:
        print("Member not found.")
        return
    pending = [t for t in txns if t["member_id"] == member_id
               and t["status"] == "Returned" and t["fine_paid"] == "No"]
    if not pending:
        print("No unpaid fines for this member.")
        return
    for t in pending:
        print("  %s  Book %s  Fine Rs.%s" % (t["txn_id"], t["book_id"], t["fine"]))
    choice = get_text("Enter Transaction ID to pay (or ALL): ").upper()
    paid_total = 0
    for t in pending:
        if choice == "ALL" or t["txn_id"] == choice:
            t["fine_paid"] = "Yes"
            paid_total += int(t["fine"])
    if paid_total == 0:
        print("Invalid Transaction ID. Nothing was paid.")
    else:
        save_csv(TXN_FILE, TXN_FIELDS, txns)
        print("Payment recorded: Rs.%d" % paid_total)


# ----------------------------------------------------------------------
# 8. REPORTS AND ANALYSIS
# ----------------------------------------------------------------------
def show_overdue(books, members, txns):
    print("\n--- Overdue Books Report ---")
    as_of = get_date("Report date")
    overdue = get_overdue(txns, as_of)
    if not overdue:
        print("No overdue books as on", as_of.strftime("%d-%m-%Y"))
        return
    # most-late books first
    overdue.sort(key=lambda t: date.fromisoformat(t["due_date"]))
    print("As on %s\n" % as_of.strftime("%d-%m-%Y"))
    print("%-6s %-16s %-26s %-11s %-5s %s" %
          ("Txn", "Member", "Book", "Due", "Late", "Fine so far"))
    total = 0
    for t in overdue:
        member = find_by_id(members, "member_id", t["member_id"])
        book = find_by_id(books, "book_id", t["book_id"])
        fine, days_late = calculate_fine(date.fromisoformat(t["due_date"]), as_of)
        total += fine
        print("%-6s %-16s %-26s %-11s %-5d Rs.%d" % (
            t["txn_id"], member["name"][:15], book["title"][:25],
            fmt(t["due_date"]), days_late, fine))
    print("\nBooks overdue: %d | Total fine accruing: Rs.%d" % (len(overdue), total))


def member_status(members, txns):
    print("\n--- Member Status ---")
    member = find_by_id(members, "member_id", get_text("Member ID: ").upper())
    if member is None:
        print("Member not found.")
        return
    as_of = get_date("Status as on")
    mid = member["member_id"]
    score = member_score(mid, txns, as_of)
    allowed, reason = can_borrow(member, txns, as_of)
    print("\nName          :", member["name"], "(%s)" % member["member_type"])
    print("Books issued  : %d of %d allowed" %
          (count_issued(mid, txns), BORROW_LIMIT[member["member_type"]]))
    print("Unpaid fines  : Rs.%d" % unpaid_fine(mid, txns))
    print("Score         : %d/100 (%s)" % (score, standing(score)))
    print("Can borrow now:", "Yes" if allowed else "No - " + reason)


def fine_summary(books, txns):
    """Total collected/pending fines and a text bar chart by category."""
    collected = 0
    pending = 0
    by_category = {}
    for t in txns:
        if t["status"] == "Returned" and int(t["fine"]) > 0:
            amount = int(t["fine"])
            if t["fine_paid"] == "Yes":
                collected += amount
            else:
                pending += amount
            book = find_by_id(books, "book_id", t["book_id"])
            category = book["category"] if book else "Unknown"
            by_category[category] = by_category.get(category, 0) + amount
    return collected, pending, by_category


def show_fine_summary(books, txns):
    print("\n--- Fine Summary ---")
    collected, pending, by_category = fine_summary(books, txns)
    print("Fines collected: Rs.%d" % collected)
    print("Fines pending  : Rs.%d" % pending)
    if not by_category:
        print("No fines have been charged yet.")
        return
    print("\nFine by book category:")
    biggest = max(by_category.values())
    for category in sorted(by_category, key=by_category.get, reverse=True):
        bar = "#" * max(1, round(by_category[category] / biggest * 25))
        print("  %-18s %-25s Rs.%d" % (category[:17], bar, by_category[category]))


def popular_books(books, txns, top=5):
    """Return the most borrowed books as a list of (title, times)."""
    counts = {}
    for t in txns:
        counts[t["book_id"]] = counts.get(t["book_id"], 0) + 1
    ranked = sorted(counts.items(), key=lambda item: item[1], reverse=True)
    result = []
    for book_id, times in ranked[:top]:
        book = find_by_id(books, "book_id", book_id)
        result.append((book["title"] if book else book_id, times))
    return result


def show_popular(books, txns):
    print("\n--- Most Borrowed Books ---")
    ranking = popular_books(books, txns)
    if not ranking:
        print("No borrowing records yet.")
        return
    for rank, (title, times) in enumerate(ranking, start=1):
        print("%d. %-32s borrowed %d time(s)" % (rank, title[:31], times))


def generate_report(books, members, txns):
    """Create a text report file summarising the whole library."""
    print("\n--- Generate Report ---")
    as_of = get_date("Report date")
    collected, pending, by_category = fine_summary(books, txns)
    overdue = get_overdue(txns, as_of)

    lines = ["LIBRARY SUMMARY REPORT",
             "As on " + as_of.strftime("%d-%m-%Y"),
             "=" * 40,
             "Books in catalogue : %d" % len(books),
             "Registered members : %d" % len(members),
             "Total transactions : %d" % len(txns),
             "Books overdue now  : %d" % len(overdue),
             "Fines collected    : Rs.%d" % collected,
             "Fines pending      : Rs.%d" % pending,
             "", "Member ranking (by reliability score):"]

    ranking = []
    for m in members:
        ranking.append((member_score(m["member_id"], txns, as_of), m["name"]))
    ranking.sort(reverse=True)
    for score, name in ranking:
        lines.append("  %-20s %3d  (%s)" % (name, score, standing(score)))

    lines.append("")
    lines.append("Most borrowed books:")
    for title, times in popular_books(books, txns):
        lines.append("  %-32s %d" % (title[:31], times))

    try:
        with open(REPORT_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print("\n".join(lines))
        print("\nReport saved to", REPORT_FILE)
    except OSError:
        print("Error: could not write the report file.")


# ----------------------------------------------------------------------
# 9. MAIN MENU
# ----------------------------------------------------------------------
def show_menu():
    print("\n===== LIBRARY BOOK RETURN & FINE TRACKER =====")
    print(" 1. Add book              7. Overdue report")
    print(" 2. Register member       8. Pay fine")
    print(" 3. View all books        9. Member status")
    print(" 4. Search books         10. Fine summary")
    print(" 5. Issue book           11. Most borrowed books")
    print(" 6. Return book          12. Generate report file")
    print(" 0. Exit")


def main():
    books = load_csv(BOOKS_FILE, BOOK_FIELDS)
    members = load_csv(MEMBERS_FILE, MEMBER_FIELDS)
    txns = load_csv(TXN_FILE, TXN_FIELDS)

    while True:
        show_menu()
        try:
            choice = input("Enter your choice: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if choice == "1":
            add_book(books)
        elif choice == "2":
            add_member(members)
        elif choice == "3":
            view_books(books)
        elif choice == "4":
            search_books(books)
        elif choice == "5":
            issue_book(books, members, txns)
        elif choice == "6":
            return_book(books, members, txns)
        elif choice == "7":
            show_overdue(books, members, txns)
        elif choice == "8":
            pay_fine(members, txns)
        elif choice == "9":
            member_status(members, txns)
        elif choice == "10":
            show_fine_summary(books, txns)
        elif choice == "11":
            show_popular(books, txns)
        elif choice == "12":
            generate_report(books, members, txns)
        elif choice == "0":
            print("Goodbye!")
            break
        else:
            print("Invalid choice. Please enter a number from 0 to 12.")


if __name__ == "__main__":
    main()
