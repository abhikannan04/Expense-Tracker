from fastmcp import FastMCP
import os
import math
import sqlite3
import datetime
from typing import Optional
from splitwise_helper import SplitwiseManager
from dotenv import load_dotenv

load_dotenv()

# Initialize FastMCP server
mcp = FastMCP("My Local Tools")

# Initialize Splitwise Manager
splitwise_manager = SplitwiseManager()

# Database Configuration
DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'expenses.db')
PERSONAL_DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'personal_finance.db')

ALLOWED_CATEGORIES = [
    "health", "travel", "entertainment", "education", 
    "rent", "other",
    "food", "grocery", "maid",
    "water", "electricity",
    "investment" , "savings"
]

def init_db():
    try:
        # 1. Main Expenses DB
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    amount REAL NOT NULL,
                    description TEXT,
                    date TEXT NOT NULL,
                    personal_share REAL,
                    splitwise_id INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            # Migration for existing table
            try:
                cursor.execute("ALTER TABLE expenses ADD COLUMN personal_share REAL")
                cursor.execute("ALTER TABLE expenses ADD COLUMN splitwise_id INTEGER")
                print("Migrated 'expenses' table with new columns.")
            except sqlite3.OperationalError:
                pass # Columns likely exist
                
            conn.commit()
            
        # 2. Personal Finance DB
        with sqlite3.connect(PERSONAL_DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS personal_expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    amount REAL NOT NULL,
                    description TEXT,
                    date TEXT NOT NULL,
                    source TEXT, -- 'LOCAL', 'SPLITWISE', 'MERGED'
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.commit()
            
    except Exception as e:
        print(f"Database initialization error: {e}")

# Initialize DB on start
init_db()

@mcp.tool()
def calculate(expression: str) -> str:
    """
    Evaluate a mathematical expression.
    Supports basic arithmetic (+, -, *, /) and math functions (sin, cos, sqrt, etc.).
    Example: '2 + 2', 'sqrt(16)', 'total * 0.15'
    """
    try:
        # Create a safe dictionary of allowed names
        allowed_names = {k: v for k, v in math.__dict__.items() if not k.startswith("__")}
        
        # Evaluate the expression
        result = eval(expression, {"__builtins__": None}, allowed_names)
        return str(result)
    except Exception as e:
        return f"Error: {str(e)}"

@mcp.tool()
def list_directory(path: str) -> str:
    """
    List contents of a directory.
    Args:
        path: The absolute path to the directory.
    """
    try:
        if not os.path.isabs(path):
            return "Error: Path must be absolute."
        
        if not os.path.exists(path):
            return f"Error: Path '{path}' does not exist."
            
        items = os.listdir(path)
        output = []
        for item in items:
            full_path = os.path.join(path, item)
            kind = "DIR" if os.path.isdir(full_path) else "FILE"
            output.append(f"[{kind}] {item}")
            
        return "\n".join(output) if output else "(Empty directory)"
    except Exception as e:
        return f"Error listing directory: {str(e)}"

@mcp.tool()
def read_file(path: str) -> str:
    """
    Read the contents of a text file.
    Args:
        path: The absolute path to the file.
    """
    try:
        if not os.path.isabs(path):
            return "Error: Path must be absolute."
        
        if not os.path.exists(path):
            return f"Error: File '{path}' does not exist."
            
        if not os.path.isfile(path):
            return f"Error: '{path}' is not a file."
            
        with open(path, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        return f"Error reading file: {str(e)}"

@mcp.tool()
def write_file(path: str, content: str) -> str:
    """
    Write content to a file. Creates the file if it doesn't exist, overwrites if it does.
    Args:
        path: The absolute path to the file.
        content: The text content to write.
    """
    try:
        if not os.path.isabs(path):
            return "Error: Path must be absolute."
            
        # Create directory if it doesn't exist
        directory = os.path.dirname(path)
        if directory and not os.path.exists(directory):
            os.makedirs(directory)
            
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
            
        return f"Successfully wrote to '{path}'"
    except Exception as e:
        return f"Error writing to file: {str(e)}"

@mcp.tool()
def add_expense(category: str, amount: float, description: str, date: str = None) -> str:
    """
    Add a new expense.
    Args:
        category: Must be one of: health, travel, entertainment, education, rent, other, food, grocery, maid, water, electricity, investment, savings.
        amount: The cost of the expense.
        description: A brief description of the expense.
        date: Optional date of the expense (YYYY-MM-DD). Defaults to today.
    """
    if category not in ALLOWED_CATEGORIES:
        return f"Error: Category must be one of {', '.join(ALLOWED_CATEGORIES)}"
    
    if start_date := date:
         try:
            datetime.datetime.strptime(start_date, "%Y-%m-%d")
         except ValueError:
            return "Error: Date must be in YYYY-MM-DD format"
    else:
        date = datetime.date.today().isoformat()

@mcp.tool()
def add_expense(category: str, amount: float, description: str, date: str = None) -> str:
    """
    Add a new expense.
    - AUTO-POSTS to Splitwise if a matching Group is found (by Category similarity).
    - If matched to a Group, 'personal_share' is calculated by Splitwise.
    - If NO Group match, adds to Splitwise as a 'Personal Expense' (Non-group).
    
    Args:
        category: Must be one of: health, travel, entertainment, education, rent, other, food, grocery, maid, water, electricity, investment, savings.
        amount: The cost of the expense.
        description: A brief description of the expense.
        date: Optional date of the expense (YYYY-MM-DD). Defaults to today.
    """
    if category not in ALLOWED_CATEGORIES:
        return f"Error: Category must be one of {', '.join(ALLOWED_CATEGORIES)}"
    
    if start_date := date:
         try:
            datetime.datetime.strptime(start_date, "%Y-%m-%d")
         except ValueError:
            return "Error: Date must be in YYYY-MM-DD format"
    else:
        date = datetime.date.today().isoformat()

    # --- AUTO-ADD SPLITWISE LOGIC ---
    from thefuzz import fuzz
    
    splitwise_id = None
    personal_share = amount # Default to full amount (Personal)
    splitwise_status = "Skipped"

    try:
        groups = splitwise_manager.get_groups()
        matched_group_id = None
        matched_group_name = None
        
        # 0. SMART PREDICTION (Historical Patterns)
        # 0. SMART PREDICTION (Historical Patterns)
        try:
            prediction_stats = splitwise_manager.analyze_spending_patterns()
            # Check if any token in description exists in map
            desc_tokens = description.lower().split()
            
            for token in desc_tokens:
                if token in prediction_stats:
                    group_counts = prediction_stats[token]
                    total_uses = sum(group_counts.values())
                    
                    # Sort groups by frequency
                    sorted_groups = sorted(group_counts.items(), key=lambda item: item[1], reverse=True)
                    best_group_id, best_count = sorted_groups[0]
                    
                    confidence = best_count / total_uses
                    
                    # Lookup names
                    best_group_name = next((g['name'] for g in groups if g['id'] == best_group_id), "Unknown Group")
                    
                    print(f"Token '{token}': Best Group {best_group_name} ({best_count}/{total_uses}, Conf: {confidence:.2f})")

                    if confidence >= 0.70:
                        # High Confidence Match
                        matched_group_id = best_group_id
                        matched_group_name = best_group_name
                        splitwise_status = f"Smart-Matched to Group '{matched_group_name}'"
                        break
                    elif total_uses >= 3:
                        # Ambiguous (Significant data but mixed usage)
                        # Construct ambiguity message
                        msg = f"Ambiguity detected for '{token}'. It matches multiple groups:\n"
                        for gid, count in sorted_groups[:3]: # Show top 3
                            gname = next((g['name'] for g in groups if g['id'] == gid), "Unknown")
                            msg += f"- {gname}: {count} times\n"
                        msg += "Please specify the group in your request (e.g., 'Dinner (Flatmates)'). Expense NOT added."
                        return msg
                        
                    # If low confidence and low data, fall through to Fuzzy Match
        except Exception as e:
            print(f"Prediction Warning: {e}")

        # 1. Fuzzy Match Group (Fallback if no prediction)
        if not matched_group_id:
            # Strategy: Check if Description contains group name OR Category matches group name
            # Prioritize Category for generic matching?
            # User said: "add 500 for grocery... check similarity grup for grocery"
            
            best_score = 0
            
            for g in groups:
                # Check Category similarity
                cat_score = fuzz.token_set_ratio(category, g['name'])
                # Check Description too?
                desc_score = fuzz.token_set_ratio(description, g['name'])
                
                score = max(cat_score, desc_score)
                
                if score > 70 and score > best_score:
                    best_score = score
                    matched_group_id = g['id']
                    matched_group_name = g['name']
                    splitwise_status = f"Fuzzy-Matched to Group '{matched_group_name}'"
        
        if matched_group_id:
            # CREATE IN GROUP
            print(f"Auto-Adding to Splitwise Group: {matched_group_name}")
            personal_share, splitwise_id = splitwise_manager.create_expense(
                amount=amount, 
                description=description, 
                group_id=matched_group_id
            )
            splitwise_status = f"Added to Group '{matched_group_name}'"
        else:
            # CREATE AS PERSONAL (Non-group)
            print("No group match. Adding as Personal Expense on Splitwise.")
            personal_share, splitwise_id = splitwise_manager.create_expense(
                amount=amount, 
                description=description, 
                group_id=None # Personal
            )
            
            # For Personal Expenses (Non-group), personal share IS the amount.
            # But create_expense should return that anyway.
            splitwise_status = "Added as Personal Expense"

    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"Splitwise Auto-Add Failed: {e}")
        splitwise_status = f"Failed ({str(e)})"
        # Fallback: Personal Share = Amount

    # --- SAVE TO LOCAL DB ---
    try:
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO expenses (category, amount, description, date, personal_share, splitwise_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (category, amount, description, date, personal_share, splitwise_id))
            conn.commit()
            return f"Expense added: {category} - ₹{amount} ({splitwise_status}). Your Share: ₹{personal_share}"
    except Exception as e:
        return f"Error adding expense: {str(e)}"

@mcp.tool()
def edit_expense(expense_id: int, category: Optional[str] = None, amount: Optional[float] = None, description: Optional[str] = None, date: Optional[str] = None) -> str:
    """
    Edit an existing expense by ID. Provide only the fields you want to update.
    Args:
        expense_id: The ID of the expense to edit.
        category: New category (optional).
        amount: New amount (optional).
        description: New description (optional).
        date: New date (YYYY-MM-DD) (optional).
    """
    updates = []
    params = []

    if category:
        if category not in ALLOWED_CATEGORIES:
             return f"Error: Category must be one of {', '.join(ALLOWED_CATEGORIES)}"
        updates.append("category = ?")
        params.append(category)
    if amount is not None:
        updates.append("amount = ?")
        params.append(amount)
    if description:
        updates.append("description = ?")
        params.append(description)
    if date:
        try:
            datetime.datetime.strptime(date, "%Y-%m-%d")
            updates.append("date = ?")
            params.append(date)
        except ValueError:
            return "Error: Date must be in YYYY-MM-DD format"
            
    if not updates:
        return "No changes provided."

    params.append(expense_id)
    
    try:
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute(f'''
                UPDATE expenses 
                SET {', '.join(updates)}
                WHERE id = ?
            ''', params)
            if cursor.rowcount == 0:
                return f"Error: Expense with ID {expense_id} not found."
            conn.commit()
            return f"Expense {expense_id} updated successfully."
    except Exception as e:
        return f"Error editing expense: {str(e)}"

@mcp.tool()
def delete_expense(expense_id: int) -> str:
    """
    Delete an expense by ID.
    Args:
        expense_id: The ID of the expense to delete.
    """
    try:
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM expenses WHERE id = ?', (expense_id,))
            if cursor.rowcount == 0:
                return f"Error: Expense with ID {expense_id} not found."
            conn.commit()
            return f"Expense {expense_id} deleted successfully."
    except Exception as e:
        return f"Error deleting expense: {str(e)}"

@mcp.tool()
def view_total_expenses(category: str = None, start_date: str = None, end_date: str = None) -> str:
    """
    View TOTAL / RAW transaction log from the main database.
    - Matches the FULL BILL amount (e.g., you paid 4000 for a group dinner).
    - detailed log of what you paid upfront.
    - different from 'personal' expenses which are your calculated share.
    
    Args:
        category: Filter by category (optional).
        start_date: Filter start date YYYY-MM-DD (optional).
        end_date: Filter end date YYYY-MM-DD (optional).
    """
    query = "SELECT id, date, category, amount, description FROM expenses WHERE 1=1"
    params = []

    if category:
        query += " AND category = ?"
        params.append(category)
    
    if start_date:
        query += " AND date >= ?"
        params.append(start_date)
        
    if end_date:
        query += " AND date <= ?"
        params.append(end_date)
        
    query += " ORDER BY date DESC"

    try:
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            
            if not rows:
                return "No expenses found matching the criteria."
            
            output = ["ID | Date | Category | Amount | Description"]
            output.append("-" * 60)
            for row in rows:
                output.append(f"{row[0]} | {row[1]} | {row[2]} | ₹{row[3]} | {row[4]}")
            
            return "\n".join(output)
    except Exception as e:
        return f"Error viewing expenses: {str(e)}"

@mcp.tool()
def expense_summary() -> str:
    """
    Get a summary of total expenses by category.
    """
    try:
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT category, SUM(amount) 
                FROM expenses 
                GROUP BY category
                ORDER BY SUM(amount) DESC
            ''')
            rows = cursor.fetchall()
            
            if not rows:
                return "No expenses recorded yet."
            
            output = ["Category Summary", "-" * 20]
            total_all = 0
            for cat, total in rows:
                output.append(f"{cat}: ₹{total:.2f}")
                total_all += total
            
            output.append("-" * 20)
            output.append(f"TOTAL: ₹{total_all:.2f}")
            
            return "\n".join(output)
    except Exception as e:
        return f"Error generating summary: {str(e)}"

@mcp.tool()
def get_splitwise_expenses(limit: int = 10) -> str:
    """
    Fetch recent expenses from Splitwise and calculate your personal share.
    Args:
        limit: Number of recent expenses to fetch (default 10).
    """
    try:
        expenses = splitwise_manager.get_personal_expenses(limit=limit)
        
        if not expenses:
            return "No recent expenses found."
            
        if "error" in expenses[0]:
            return expenses[0]["error"]
            
        output = ["Splitwise Personal Expenses", "-" * 40]
        total_share = 0.0
        
        for exp in expenses:
            date_str = exp['date']
            # splitwise date is often full ISO string, shorten it if possible
            if 'T' in date_str:
                date_str = date_str.split('T')[0]
                
            line = f"{date_str} | {exp['description']} | Share: ₹{exp['my_share']:.2f} (Total: ₹{exp['total_cost']:.2f})"
            output.append(line)
            total_share += exp['my_share']
            
        output.append("-" * 40)
        output.append(f"TOTAL PERSONAL SHARE (Recent {limit}): ₹{total_share:.2f}")
        
        return "\n".join(output)
    except Exception as e:
        return f"Error fetching Splitwise expenses: {str(e)}"


@mcp.tool()
def view_personal_expenses(days: int = 30) -> str:
    """
    View your PERSONAL SHARE of expenses (from single DB).
    - Shows the 'personal_share' column.
    - If 'personal_share' is missing (older data), falls back to 'amount'.
    
    Args:
        days: Number of past days to view.
    """
    try:
        end_date = datetime.date.today()
        start_date = end_date - datetime.timedelta(days=days)
        start_date_str = start_date.isoformat()
        end_date_str = end_date.isoformat()
        
        with sqlite3.connect(DB_FILE) as conn:
            cursor = conn.cursor()
            # Fetch personal_share. Coalesce to amount if null.
            cursor.execute('''
                SELECT date, description, category, COALESCE(personal_share, amount) as share, amount
                FROM expenses
                WHERE date >= ? AND date <= ?
                ORDER BY date DESC
            ''', (start_date_str, end_date_str))
            rows = cursor.fetchall()
            
            if not rows:
                return "No expenses found for this period."
                
            output = ["Personal Expense Report", "======================="]
            total_share = 0.0
            
            output.append(f"{'Date':<12} | {'Description':<30} | {'Personal':<10} | {'Total Bill'}")
            output.append("-" * 75)
            
            for r in rows:
                share = r[3]
                total_bill = r[4]
                output.append(f"{r[0]:<12} | {r[1][:30]:<30} | ₹{share:<9.2f} | ₹{total_bill:.2f}")
                total_share += share
                
            output.append("-" * 75)
            output.append(f"TOTAL PERSONAL COST: ₹{total_share:.2f}")
            
            return "\n".join(output)
            
    except Exception as e:
        return f"Error viewing personal expenses: {str(e)}"

if __name__ == "__main__":
    mcp.run()
