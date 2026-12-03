"""Deterministic financial tools; no model-generated arithmetic."""
from decimal import Decimal, InvalidOperation
import ast
import operator

FIELDS = ('revenue','cogs','operating_expenses','net_profit','operating_cash_flow','cash','current_assets','current_liabilities','total_debt','equity','inventory','receivables','payables','fixed_costs','unit_price','unit_variable_cost','marketing_spend','new_customers','customers','repeat_customers','debt_service','investment_cost','investment_gain','units_sold','interest_expense','ebit','employees')

def number(value):
    if value is None or value == '' or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
        if result.is_finite() and abs(result) <= Decimal('1e18'):
            return result
    except (InvalidOperation, ValueError):
        pass
    return None

def ratio(a, b, multiplier=1):
    if a is None or b is None or b <= 0:
        return None
    return a / b * multiplier

def difference(a, b):
    if a is None or b is None:
        return None
    return a - b

def average(a, b):
    if a is None or b is None:
        return None
    return (a + b) / 2

def serial(value):
    if value is None:
        return None
    return str(value.quantize(Decimal('0.0001')))

def calculate(current, previous=None):
    previous = previous or {}
    data = {key: number(current.get(key)) for key in FIELDS}
    prior = {key: number(previous.get(key)) for key in FIELDS}
    r = data['revenue']; c = data['cogs']; p = data['net_profit']
    contribution = difference(data['unit_price'], data['unit_variable_cost'])
    cash_flow = data['operating_cash_flow']
    burn = -cash_flow if cash_flow is not None and cash_flow < 0 else None
    return {
        'gross_profit': difference(r,c),
        'gross_margin_pct': ratio(difference(r,c),r,100),
        'net_margin_pct': ratio(p,r,100),
        'revenue_growth_pct': ratio(difference(r,prior['revenue']),prior['revenue'],100),
        'working_capital': difference(data['current_assets'],data['current_liabilities']),
        'current_ratio': ratio(data['current_assets'],data['current_liabilities']),
        'quick_ratio': ratio(difference(data['current_assets'],data['inventory']),data['current_liabilities']),
        'debt_to_equity': ratio(data['total_debt'],data['equity']),
        'break_even_units': ratio(data['fixed_costs'],contribution),
        'contribution_margin_pct': ratio(contribution,data['unit_price'],100),
        'cash_runway_months_proxy': ratio(data['cash'],burn),
        'inventory_turnover_monthly': ratio(c,average(data['inventory'],prior['inventory'])),
        'receivable_days_proxy': ratio(data['receivables'],r,30),
        'payable_days_proxy': ratio(data['payables'],c,30),
        'acquisition_cost': ratio(data['marketing_spend'],data['new_customers']),
        'repeat_customer_pct': ratio(data['repeat_customers'],data['customers'],100),
        'debt_service_coverage_proxy': ratio(cash_flow,data['debt_service']),
        'roi_pct': ratio(difference(data['investment_gain'],data['investment_cost']),data['investment_cost'],100),
        'interest_coverage': ratio(data['ebit'],data['interest_expense']),
        'revenue_per_employee': ratio(r,data['employees']),
    }

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

def evaluate_formula(expression, values):
    if len(expression) > 250:
        raise ValueError('Expression too long')
    tree = ast.parse(expression, mode='eval')
    if sum(1 for node in ast.walk(tree)) > 50:
        raise ValueError('Expression too complex')
    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int,float):
            result = number(node.value)
        elif isinstance(node, ast.Name) and node.id in values:
            result = number(values[node.id])
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            result = visit(node.operand)
            if isinstance(node.op,ast.USub):
                result = -result
        elif isinstance(node,ast.BinOp) and type(node.op) in OPS:
            result = OPS[type(node.op)](visit(node.left),visit(node.right))
        else:
            raise ValueError('Unsupported expression')
        if result is None or not result.is_finite() or abs(result) > Decimal('1e18'):
            raise ValueError('Missing or out-of-range value')
        return result
    return visit(tree)

def forecast(periods):
    values = [number(row.get('revenue')) for row in periods]
    if len(values) < 3 or any(value is None for value in values):
        return None
    changes = [values[i]-values[i-1] for i in range(1,len(values))]
    trend = sum(changes)/len(changes)
    return {'method':'mean monthly absolute change; scenario, not prediction interval','next_month':serial(max(Decimal(0),values[-1]+trend)), 'flat_scenario':serial(values[-1]), 'observations':len(values)}
