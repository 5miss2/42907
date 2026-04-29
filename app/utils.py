from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Tuple, Any

def safe_float(value: Any, default: float = 0.0) -> float:
    if value is None or value == '':
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default

def safe_int(value: Any, default: int = 0) -> int:
    if value is None or value == '':
        return default
    try:
        return int(value)
    except (ValueError, TypeError):
        return default

def safe_decimal(value: Any, default: Decimal = Decimal('0.0')) -> Decimal:
    if value is None or value == '':
        return default
    try:
        return Decimal(str(value))
    except (ValueError, TypeError):
        return default

def round_money(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

def parse_date(date_str: Any, default: Optional[date] = None) -> Optional[date]:
    if date_str is None or date_str == '':
        return default
    if isinstance(date_str, date):
        return date_str
    if isinstance(date_str, datetime):
        return date_str.date()
    try:
        return datetime.strptime(str(date_str), '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return default

def parse_datetime(datetime_str: Any, default: Optional[datetime] = None) -> Optional[datetime]:
    if datetime_str is None or datetime_str == '':
        return default
    if isinstance(datetime_str, datetime):
        return datetime_str
    if isinstance(datetime_str, date):
        return datetime.combine(datetime_str, datetime.min.time())
    try:
        return datetime.strptime(str(datetime_str), '%Y-%m-%d')
    except (ValueError, TypeError):
        pass
    try:
        return datetime.strptime(str(datetime_str), '%Y-%m-%d %H:%M:%S')
    except (ValueError, TypeError):
        return default

def calculate_rental_days(start_date: datetime, end_date: datetime) -> int:
    delta = end_date - start_date
    days = delta.days
    if days < 1:
        return 1
    return days

def calculate_rental_amount(daily_rent: float, days: int, quantity: int = 1) -> float:
    daily_rent_dec = safe_decimal(daily_rent)
    amount = daily_rent_dec * Decimal(days) * Decimal(quantity)
    return float(round_money(amount))

def is_valid_tool_code(code: str) -> bool:
    if not code or len(code) < 1 or len(code) > 50:
        return False
    return True

def is_valid_phone(phone: str) -> bool:
    if not phone:
        return True
    if len(phone) < 7 or len(phone) > 20:
        return False
    return phone.replace('-', '').replace(' ', '').isdigit()

def is_valid_id_card(id_card: str) -> bool:
    if not id_card:
        return True
    if len(id_card) not in (15, 18):
        return False
    return True

def validate_positive_number(value: Any, field_name: str) -> Tuple[bool, str, float]:
    num = safe_float(value, -1)
    if num < 0:
        return False, f'{field_name}必须大于等于0', 0.0
    return True, '', num

def validate_positive_integer(value: Any, field_name: str) -> Tuple[bool, str, int]:
    num = safe_int(value, -1)
    if num < 0:
        return False, f'{field_name}必须大于等于0', 0
    return True, '', num

def validate_required(value: Any, field_name: str) -> Tuple[bool, str]:
    if value is None or value == '':
        return False, f'{field_name}不能为空'
    return True, ''

STATUS_OPTIONS = {
    'tool': ['可用', '租用中', '维修中', '待维修'],
    'rental': ['租用中', '已归还'],
    'deposit': ['已收取', '已退还'],
    'damage': ['待处理', '处理中', '已处理'],
    'maintenance': ['维修中', '已完成']
}

def validate_status(status: str, entity_type: str) -> bool:
    if not status:
        return False
    valid_options = STATUS_OPTIONS.get(entity_type, [])
    return status in valid_options

CATEGORY_OPTIONS = [
    '电动工具', '手动工具', '测量工具', '液压工具', '起重工具',
    '切割工具', '焊接工具', '其他'
]

def validate_category(category: str) -> bool:
    if not category:
        return False
    return category in CATEGORY_OPTIONS

UNIT_OPTIONS = ['台', '套', '个', '件', '把', '箱']

def validate_unit(unit: str) -> bool:
    if not unit:
        return False
    return unit in UNIT_OPTIONS
