from splitwise import Splitwise
import os
from typing import List, Dict, Any

class SplitwiseManager:
    def __init__(self):
        self.consumer_key = os.getenv("SPLITWISE_CONSUMER_KEY")
        self.consumer_secret = os.getenv("SPLITWISE_CONSUMER_SECRET")
        self.api_key = os.getenv("SPLITWISE_API_KEY") # Optional
        
        if self.consumer_key and self.consumer_secret:
            try:
                self.s = Splitwise(self.consumer_key, self.consumer_secret, api_key=self.api_key)
                self.current_user = self.s.getCurrentUser()
            except Exception as e:
                print(f"Failed to initialize Splitwise: {e}")
                self.s = None
                self.current_user = None
        else:
            self.s = None
            self.current_user = None
            print("Splitwise credentials not found in env")

    def get_personal_expenses(self, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Fetches recent expenses and calculates the user's share.
        """
        if not self.s or not self.current_user:
            return [{"error": "Splitwise not initialized. Please check credentials."}]

        expenses = self.s.getExpenses(limit=limit)
        results = []
        
        user_id = self.current_user.getId()

        for expense in expenses:
            # Check if user is involved
            my_share = 0.0
            paid_share = 0.0
            
            for user in expense.getUsers():
                if user.getId() == user_id:
                    my_share = float(user.getOwedShare())
                    paid_share = float(user.getPaidShare())
            
            # If I'm not involved (shouldn't happen with getExpenses usually, but good to check)
            if my_share == 0 and paid_share == 0:
                continue

            results.append({
                "id": expense.getId(),
                "description": expense.getDescription(),
                "total_cost": float(expense.getCost()),
                "my_share": my_share,
                "date": expense.getDate(),
                "category": expense.getCategory().getName() if expense.getCategory() else "General"
            })
            
        return results

    def get_groups(self) -> List[Dict[str, Any]]:
        """Fetch user's groups."""
        if not self.s: return []
        try:
            groups = self.s.getGroups()
            return [{"id": g.getId(), "name": g.getName()} for g in groups]
        except Exception as e:
            print(f"Error fetching groups: {e}")
            return []

    def create_expense(self, amount: float, description: str, group_id: int = None, category_name: str = None) -> tuple[float, int]:
        """
        Creates an expense in Splitwise.
        Returns: (my_share, expense_id)
        """
        if not self.s or not self.current_user:
            raise Exception("Splitwise not initialized")
            
        from splitwise.expense import Expense
        from splitwise.user import ExpenseUser
        
        expense = Expense()
        expense.setCost(str(amount))
        expense.setDescription(description)
        
        my_id = self.current_user.getId()
        
        if group_id:
             expense.setGroupId(group_id)
             
             # Fetch Group Members to calculate split
             group = self.s.getGroup(group_id)
             if not group:
                 raise Exception(f"Group {group_id} not found")
                 
             members = group.getMembers()
             count = len(members)
             if count == 0:
                 raise Exception("Group has no members")
                 
             # Calculate Split
             share_base = round(amount / count, 2)
             remainder = round(amount - (share_base * count), 2)
             
             for i, member in enumerate(members):
                 u = ExpenseUser()
                 u.setId(member.getId())
                 
                 # Paid Share: I paid everything. Others 0.
                 if member.getId() == my_id:
                     u.setPaidShare(str(amount))
                 else:
                     u.setPaidShare("0.0")
                     
                 # Owed Share: Equal split 
                 owed = share_base
                 if i == 0:
                     owed += remainder
                     
                 u.setOwedShare(f"{owed:.2f}")
                 expense.addUser(u)
                 
        else:
             # Personal Expense
             me = ExpenseUser()
             me.setId(my_id)
             me.setPaidShare(str(amount))
             me.setOwedShare(str(amount))
             expense.addUser(me)
             
        created_expense, errors = self.s.createExpense(expense)
        
        if errors:
            raise Exception(f"Splitwise Error: {errors}")
            
        # Extract Results
        my_share = 0.0
        expense_id = created_expense.getId()
        
        if created_expense:
             users = created_expense.getUsers()
             for u in users:
                 if u.getId() == my_id:
                     my_share = float(u.getOwedShare())
                     break
                 
        return my_share, expense_id

    
    def analyze_spending_patterns(self) -> Dict[str, Dict[int, int]]:
        """
        Analyzes recent expenses to build a 'Keyword -> {GroupID: Count}' statistics map.
        Returns detailed counts so the caller can determine confidence and ambiguity.
        """
        if not self.s: return {}
        
        # 1. Fetch history (limit 500 for deep analysis)
        expenses = self.s.getExpenses(limit=500)
        
        # 2. Count frequencies: token -> {group_id: count}
        token_stats = {} 
        
        for e in expenses:
            group_id = e.getGroupId()
            desc = e.getDescription().lower()
            
            # Skip non-group expenses (group_id is 0 or None usually)
            if not group_id or group_id == 0:
                continue
                
            # Simple tokenization
            tokens = desc.split()
            for t in tokens:
                # Filter small words
                if len(t) < 3: continue
                
                if t not in token_stats:
                    token_stats[t] = {}
                
                token_stats[t][group_id] = token_stats[t].get(group_id, 0) + 1
                
        # Return raw stats. Logic for prediction/ambiguity moves to the caller.
        return token_stats

    def get_total_owed_by_me(self) -> float:
        """Calculates total amount owed by the user across all groups/friends"""
        pass
