from datetime import datetime, timedelta
from flask import render_template, redirect, url_for, request, flash
from flask import Blueprint
from app import db
from app.models import Tool, Customer, Rental, Deposit, ReturnRecord, Damage, Maintenance
from app.utils import (
    safe_float, safe_int, parse_date, parse_datetime,
    calculate_rental_days, calculate_rental_amount,
    validate_positive_number, validate_positive_integer,
    validate_required, validate_status, validate_category,
    STATUS_OPTIONS, CATEGORY_OPTIONS
)
from sqlalchemy import func
from sqlalchemy.orm import joinedload
from sqlalchemy.exc import SQLAlchemyError, IntegrityError

main = Blueprint('main', __name__)

def generate_rental_no() -> str:
    today = datetime.now().strftime('%Y%m%d')
    prefix = f'ZL{today}'
    try:
        count = db.session.query(func.count(Rental.id)).filter(
            Rental.rental_no.like(f'{prefix}%')
        ).scalar() + 1
        return f'{prefix}{count:04d}'
    except SQLAlchemyError:
        import random
        return f'{prefix}{random.randint(1000, 9999):04d}'

@main.route('/')
def index():
    try:
        tool_count = Tool.query.filter_by(is_active=True).count()
        available_tool_count = Tool.query.filter_by(
            is_active=True, 
            status='可用'
        ).count()
        rental_count = Rental.query.filter_by(status='租用中').count()
        today_rentals = Rental.query.filter(
            func.date(Rental.rental_date) == func.date(datetime.now())
        ).count()
        
        recent_rentals = Rental.query.options(
            joinedload(Rental.tool),
            joinedload(Rental.customer)
        ).order_by(Rental.rental_date.desc()).limit(10).all()
        
        return render_template('index.html', 
                             tool_count=tool_count,
                             available_tool_count=available_tool_count,
                             rental_count=rental_count,
                             today_rentals=today_rentals,
                             recent_rentals=recent_rentals)
    except SQLAlchemyError as e:
        flash('系统错误，请稍后重试', 'error')
        return render_template('index.html', 
                             tool_count=0,
                             available_tool_count=0,
                             rental_count=0,
                             today_rentals=0,
                             recent_rentals=[])

@main.route('/tools')
def tools():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    per_page = min(max(per_page, 10), 100)
    
    search = request.args.get('search', '').strip()
    category_filter = request.args.get('category', '')
    status_filter = request.args.get('status', '')
    
    try:
        query = Tool.query.filter_by(is_active=True)
        
        if search:
            query = query.filter(
                db.or_(
                    Tool.tool_code.ilike(f'%{search}%'),
                    Tool.tool_name.ilike(f'%{search}%'),
                    Tool.specification.ilike(f'%{search}%'),
                    Tool.brand.ilike(f'%{search}%'),
                    Tool.serial_number.ilike(f'%{search}%')
                )
            )
        
        if category_filter and category_filter in CATEGORY_OPTIONS:
            query = query.filter_by(category=category_filter)
        
        if status_filter and status_filter in STATUS_OPTIONS['tool']:
            query = query.filter_by(status=status_filter)
        
        query = query.order_by(Tool.update_time.desc(), Tool.create_time.desc())
        
        categories = db.session.query(Tool.category).filter(
            Tool.is_active == True
        ).distinct().order_by(Tool.category).all()
        categories = [c[0] for c in categories]
        
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        tools = pagination.items
        
        return render_template('tools/list.html', 
                             tools=tools,
                             pagination=pagination,
                             search=search,
                             category_filter=category_filter,
                             status_filter=status_filter,
                             categories=categories)
    except SQLAlchemyError as e:
        flash('加载工具列表失败，请稍后重试', 'error')
        return render_template('tools/list.html', 
                             tools=[],
                             pagination=None,
                             search=search,
                             category_filter=category_filter,
                             status_filter=status_filter,
                             categories=[])

@main.route('/tools/<int:id>')
def tool_detail(id):
    tool = Tool.query.filter_by(id=id, is_active=True).first_or_404()
    
    try:
        rentals = Rental.query.options(
            joinedload(Rental.customer)
        ).filter_by(tool_id=id).order_by(Rental.rental_date.desc()).all()
        
        maintenances = Maintenance.query.filter_by(tool_id=id).order_by(
            Maintenance.maintenance_date.desc()
        ).all()
        
        total_rentals = len(rentals)
        total_maintenances = len(maintenances)
        total_revenue = sum(r.rental_amount or 0 for r in rentals)
        total_maintenance_cost = sum(m.maintenance_cost or 0 for m in maintenances)
        
        return render_template('tools/detail.html',
                             tool=tool,
                             rentals=rentals,
                             maintenances=maintenances,
                             total_rentals=total_rentals,
                             total_maintenances=total_maintenances,
                             total_revenue=total_revenue,
                             total_maintenance_cost=total_maintenance_cost)
    except SQLAlchemyError as e:
        flash('加载工具详情失败，请稍后重试', 'error')
        return redirect(url_for('main.tools'))

@main.route('/tools/add', methods=['GET', 'POST'])
def add_tool():
    if request.method == 'POST':
        try:
            tool_code = request.form.get('tool_code', '').strip()
            tool_name = request.form.get('tool_name', '').strip()
            category = request.form.get('category', '')
            daily_rent = safe_float(request.form.get('daily_rent', 0))
            deposit = safe_float(request.form.get('deposit', 0))
            stock_quantity = safe_int(request.form.get('stock_quantity', 1))
            stock_quantity = max(1, stock_quantity)
            
            valid, msg = validate_required(tool_code, '工具编号')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.add_tool'))
            
            valid, msg = validate_required(tool_name, '工具名称')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.add_tool'))
            
            valid, msg = validate_required(category, '工具类别')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.add_tool'))
            
            if not validate_category(category):
                flash('请选择有效的工具类别', 'error')
                return redirect(url_for('main.add_tool'))
            
            valid, msg, daily_rent = validate_positive_number(daily_rent, '日租金')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.add_tool'))
            
            valid, msg, deposit = validate_positive_number(deposit, '押金')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.add_tool'))
            
            existing_tool = Tool.query.filter_by(tool_code=tool_code).first()
            if existing_tool:
                flash('工具编号已存在，请使用其他编号', 'error')
                return redirect(url_for('main.add_tool'))
            
            tool = Tool(
                tool_code=tool_code,
                tool_name=tool_name,
                category=category,
                specification=request.form.get('specification', '').strip(),
                unit=request.form.get('unit', '台'),
                daily_rent=daily_rent,
                deposit=deposit,
                status=request.form.get('status', '可用'),
                location=request.form.get('location', '').strip(),
                description=request.form.get('description', '').strip(),
                stock_quantity=stock_quantity,
                available_quantity=stock_quantity,
                brand=request.form.get('brand', '').strip(),
                manufacturer=request.form.get('manufacturer', '').strip(),
                serial_number=request.form.get('serial_number', '').strip(),
                purchase_date=parse_date(request.form.get('purchase_date')),
                purchase_price=safe_float(request.form.get('purchase_price', 0)),
                supplier=request.form.get('supplier', '').strip(),
                warranty_period=request.form.get('warranty_period', '').strip(),
                maintenance_cycle_days=safe_int(request.form.get('maintenance_cycle_days', 90)),
                image_url=request.form.get('image_url', '').strip()
            )
            
            db.session.add(tool)
            db.session.commit()
            
            flash('工具添加成功！', 'success')
            return redirect(url_for('main.tool_detail', id=tool.id))
            
        except IntegrityError:
            db.session.rollback()
            flash('工具编号已存在，请使用其他编号', 'error')
            return redirect(url_for('main.add_tool'))
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('添加工具失败，请稍后重试', 'error')
            return redirect(url_for('main.add_tool'))
    
    return render_template('tools/form.html', tool=None)

@main.route('/tools/edit/<int:id>', methods=['GET', 'POST'])
def edit_tool(id):
    tool = Tool.query.filter_by(id=id, is_active=True).first_or_404()
    
    if request.method == 'POST':
        try:
            tool_code = request.form.get('tool_code', '').strip()
            tool_name = request.form.get('tool_name', '').strip()
            category = request.form.get('category', '')
            daily_rent = safe_float(request.form.get('daily_rent', 0))
            deposit = safe_float(request.form.get('deposit', 0))
            new_stock = safe_int(request.form.get('stock_quantity', 1))
            new_stock = max(1, new_stock)
            
            valid, msg = validate_required(tool_code, '工具编号')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.edit_tool', id=id))
            
            valid, msg = validate_required(tool_name, '工具名称')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.edit_tool', id=id))
            
            valid, msg = validate_required(category, '工具类别')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.edit_tool', id=id))
            
            if not validate_category(category):
                flash('请选择有效的工具类别', 'error')
                return redirect(url_for('main.edit_tool', id=id))
            
            valid, msg, daily_rent = validate_positive_number(daily_rent, '日租金')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.edit_tool', id=id))
            
            valid, msg, deposit = validate_positive_number(deposit, '押金')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.edit_tool', id=id))
            
            if tool_code != tool.tool_code:
                existing_tool = Tool.query.filter_by(tool_code=tool_code).first()
                if existing_tool:
                    flash('工具编号已存在，请使用其他编号', 'error')
                    return redirect(url_for('main.edit_tool', id=id))
            
            tool.tool_code = tool_code
            tool.tool_name = tool_name
            tool.category = category
            tool.specification = request.form.get('specification', '').strip()
            tool.unit = request.form.get('unit', '台')
            tool.daily_rent = daily_rent
            tool.deposit = deposit
            tool.status = request.form.get('status', '可用')
            tool.location = request.form.get('location', '').strip()
            tool.description = request.form.get('description', '').strip()
            
            if new_stock != tool.stock_quantity:
                stock_diff = new_stock - tool.stock_quantity
                tool.available_quantity = max(0, tool.available_quantity + stock_diff)
                tool.stock_quantity = new_stock
            
            tool.brand = request.form.get('brand', '').strip()
            tool.manufacturer = request.form.get('manufacturer', '').strip()
            tool.serial_number = request.form.get('serial_number', '').strip()
            tool.purchase_date = parse_date(request.form.get('purchase_date'))
            tool.purchase_price = safe_float(request.form.get('purchase_price', 0))
            tool.supplier = request.form.get('supplier', '').strip()
            tool.warranty_period = request.form.get('warranty_period', '').strip()
            tool.maintenance_cycle_days = safe_int(request.form.get('maintenance_cycle_days', 90))
            tool.image_url = request.form.get('image_url', '').strip()
            
            db.session.commit()
            flash('工具信息更新成功！', 'success')
            return redirect(url_for('main.tool_detail', id=tool.id))
            
        except IntegrityError:
            db.session.rollback()
            flash('工具编号已存在，请使用其他编号', 'error')
            return redirect(url_for('main.edit_tool', id=id))
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('更新工具失败，请稍后重试', 'error')
            return redirect(url_for('main.edit_tool', id=id))
    
    return render_template('tools/form.html', tool=tool)

@main.route('/tools/delete/<int:id>', methods=['POST'])
def delete_tool(id):
    tool = Tool.query.filter_by(id=id, is_active=True).first_or_404()
    
    try:
        if tool.rentals.count() > 0:
            flash('该工具已有租用记录，无法删除', 'error')
            return redirect(url_for('main.tool_detail', id=id))
        
        tool.is_active = False
        db.session.commit()
        flash('工具删除成功！', 'success')
        return redirect(url_for('main.tools'))
        
    except SQLAlchemyError as e:
        db.session.rollback()
        flash('删除工具失败，请稍后重试', 'error')
        return redirect(url_for('main.tool_detail', id=id))

@main.route('/customers')
def customers():
    try:
        customers = Customer.query.filter_by(is_active=True).order_by(
            Customer.create_time.desc()
        ).all()
        return render_template('customers/list.html', customers=customers)
    except SQLAlchemyError as e:
        flash('加载客户列表失败，请稍后重试', 'error')
        return render_template('customers/list.html', customers=[])

@main.route('/customers/add', methods=['GET', 'POST'])
def add_customer():
    if request.method == 'POST':
        try:
            customer_name = request.form.get('customer_name', '').strip()
            
            valid, msg = validate_required(customer_name, '客户名称')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.add_customer'))
            
            customer = Customer(
                customer_name=customer_name,
                phone=request.form.get('phone', '').strip(),
                id_card=request.form.get('id_card', '').strip(),
                address=request.form.get('address', '').strip(),
                contact_person=request.form.get('contact_person', '').strip()
            )
            db.session.add(customer)
            db.session.commit()
            flash('客户添加成功！', 'success')
            return redirect(url_for('main.customers'))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('添加客户失败，请稍后重试', 'error')
            return redirect(url_for('main.add_customer'))
    
    return render_template('customers/form.html', customer=None)

@main.route('/customers/edit/<int:id>', methods=['GET', 'POST'])
def edit_customer(id):
    customer = Customer.query.filter_by(id=id, is_active=True).first_or_404()
    
    if request.method == 'POST':
        try:
            customer_name = request.form.get('customer_name', '').strip()
            
            valid, msg = validate_required(customer_name, '客户名称')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.edit_customer', id=id))
            
            customer.customer_name = customer_name
            customer.phone = request.form.get('phone', '').strip()
            customer.id_card = request.form.get('id_card', '').strip()
            customer.address = request.form.get('address', '').strip()
            customer.contact_person = request.form.get('contact_person', '').strip()
            
            db.session.commit()
            flash('客户信息更新成功！', 'success')
            return redirect(url_for('main.customers'))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('更新客户失败，请稍后重试', 'error')
            return redirect(url_for('main.edit_customer', id=id))
    
    return render_template('customers/form.html', customer=customer)

@main.route('/rentals')
def rentals():
    status_filter = request.args.get('status', '全部')
    try:
        query = Rental.query.options(
            joinedload(Rental.tool),
            joinedload(Rental.customer)
        )
        
        if status_filter != '全部' and status_filter in STATUS_OPTIONS['rental']:
            query = query.filter_by(status=status_filter)
        
        rentals = query.order_by(Rental.rental_date.desc()).all()
        return render_template('rentals/list.html', rentals=rentals, current_status=status_filter)
    except SQLAlchemyError as e:
        flash('加载租用列表失败，请稍后重试', 'error')
        return render_template('rentals/list.html', rentals=[], current_status=status_filter)

@main.route('/rentals/add', methods=['GET', 'POST'])
def add_rental():
    if request.method == 'POST':
        try:
            tool_id = safe_int(request.form.get('tool_id', 0))
            customer_id = safe_int(request.form.get('customer_id', 0))
            rental_quantity = safe_int(request.form.get('rental_quantity', 1))
            
            valid, msg, tool_id = validate_positive_integer(tool_id, '工具')
            if not valid:
                flash('请选择工具', 'error')
                return redirect(url_for('main.add_rental'))
            
            valid, msg, customer_id = validate_positive_integer(customer_id, '客户')
            if not valid:
                flash('请选择客户', 'error')
                return redirect(url_for('main.add_rental'))
            
            valid, msg, rental_quantity = validate_positive_integer(rental_quantity, '租用数量')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.add_rental'))
            
            tool = Tool.query.filter_by(id=tool_id, is_active=True).first()
            if not tool:
                flash('所选工具不存在', 'error')
                return redirect(url_for('main.add_rental'))
            
            if tool.status != '可用':
                flash('所选工具当前不可用', 'error')
                return redirect(url_for('main.add_rental'))
            
            if tool.available_quantity < rental_quantity:
                flash(f'可用数量不足，当前可用：{tool.available_quantity}', 'error')
                return redirect(url_for('main.add_rental'))
            
            customer = Customer.query.filter_by(id=customer_id, is_active=True).first()
            if not customer:
                flash('所选客户不存在', 'error')
                return redirect(url_for('main.add_rental'))
            
            rental_date_str = request.form.get('rental_date', '')
            rental_date = parse_datetime(rental_date_str)
            if not rental_date:
                rental_date = datetime.now()
            
            expected_return_date = None
            expected_return_str = request.form.get('expected_return_date', '')
            if expected_return_str:
                expected_return_date = parse_datetime(expected_return_str)
            
            rental = Rental(
                rental_no=generate_rental_no(),
                tool_id=tool_id,
                customer_id=customer_id,
                rental_quantity=rental_quantity,
                rental_date=rental_date,
                expected_return_date=expected_return_date,
                daily_rent=tool.daily_rent,
                deposit_amount=tool.deposit * rental_quantity,
                operator=request.form.get('operator', '').strip(),
                remarks=request.form.get('remarks', '').strip()
            )
            
            db.session.add(rental)
            
            tool.available_quantity -= rental_quantity
            if tool.available_quantity <= 0:
                tool.status = '租用中'
            
            db.session.commit()
            flash('租用登记成功！', 'success')
            return redirect(url_for('main.rentals'))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('租用登记失败，请稍后重试', 'error')
            return redirect(url_for('main.add_rental'))
    
    try:
        available_tools = Tool.query.filter_by(
            is_active=True, 
            status='可用'
        ).filter(Tool.available_quantity > 0).all()
        customers = Customer.query.filter_by(is_active=True).all()
    except SQLAlchemyError as e:
        available_tools = []
        customers = []
        flash('加载数据失败，请稍后重试', 'error')
    
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('rentals/form.html', 
                         rental=None,
                         available_tools=available_tools,
                         customers=customers,
                         today=today)

@main.route('/rentals/<int:id>')
def rental_detail(id):
    try:
        rental = Rental.query.options(
            joinedload(Rental.tool),
            joinedload(Rental.customer)
        ).get_or_404(id)
        
        deposits = Deposit.query.filter_by(rental_id=id).all()
        returns = ReturnRecord.query.filter_by(rental_id=id).all()
        damages = Damage.query.filter_by(rental_id=id).all()
        
        return render_template('rentals/detail.html', 
                             rental=rental,
                             deposits=deposits,
                             returns=returns,
                             damages=damages)
    except SQLAlchemyError as e:
        flash('加载租用详情失败，请稍后重试', 'error')
        return redirect(url_for('main.rentals'))

@main.route('/rentals/return/<int:id>', methods=['GET', 'POST'])
def return_tool(id):
    rental = Rental.query.options(
        joinedload(Rental.tool),
        joinedload(Rental.customer)
    ).get_or_404(id)
    
    if rental.status != '租用中':
        flash('该租用已处理完毕', 'error')
        return redirect(url_for('main.rental_detail', id=id))
    
    if request.method == 'POST':
        try:
            return_date_str = request.form.get('return_date', '')
            return_date = parse_datetime(return_date_str)
            if not return_date:
                return_date = datetime.now()
            
            return_quantity = safe_int(request.form.get('return_quantity', 1))
            return_status = request.form.get('return_status', '正常')
            additional_charges = safe_float(request.form.get('additional_charges', 0))
            deposit_refund = safe_float(request.form.get('deposit_refund', 0))
            
            valid, msg, return_quantity = validate_positive_integer(return_quantity, '归还数量')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.return_tool', id=id))
            
            if return_quantity > rental.rental_quantity:
                flash('归还数量不能大于租用数量', 'error')
                return redirect(url_for('main.return_tool', id=id))
            
            valid, msg, additional_charges = validate_positive_number(additional_charges, '其他费用')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.return_tool', id=id))
            
            valid, msg, deposit_refund = validate_positive_number(deposit_refund, '押金退还')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.return_tool', id=id))
            
            rental_days = calculate_rental_days(rental.rental_date, return_date)
            rental_amount = calculate_rental_amount(
                rental.daily_rent, 
                rental_days, 
                return_quantity
            )
            total_amount = rental_amount + additional_charges
            
            return_record = ReturnRecord(
                rental_id=rental.id,
                return_date=return_date,
                return_quantity=return_quantity,
                return_status=return_status,
                inspection_results=request.form.get('inspection_results', '').strip(),
                rental_days=rental_days,
                rental_amount=rental_amount,
                additional_charges=additional_charges,
                total_amount=total_amount,
                deposit_refund=deposit_refund,
                operator=request.form.get('operator', '').strip(),
                remarks=request.form.get('remarks', '').strip()
            )
            
            rental.actual_return_date = return_date
            rental.rental_amount = rental_amount
            rental.status = '已归还'
            
            tool = rental.tool
            tool.available_quantity += return_quantity
            
            if return_status == '正常':
                if tool.available_quantity > 0:
                    tool.status = '可用'
            elif return_status == '损坏' or return_status == '部分损坏':
                tool.status = '待维修'
            
            db.session.add(return_record)
            db.session.commit()
            
            flash('工具归还成功！', 'success')
            return redirect(url_for('main.rental_detail', id=id))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('归还工具失败，请稍后重试', 'error')
            return redirect(url_for('main.return_tool', id=id))
    
    today = datetime.now().strftime('%Y-%m-%d')
    rental_days = calculate_rental_days(rental.rental_date, datetime.now())
    estimated_amount = calculate_rental_amount(
        rental.daily_rent, 
        rental_days, 
        rental.rental_quantity
    )
    
    return render_template('rentals/return.html',
                         rental=rental,
                         today=today,
                         estimated_days=rental_days,
                         estimated_amount=estimated_amount)

@main.route('/deposits')
def deposits():
    try:
        deposits = Deposit.query.options(
            joinedload(Deposit.rental).joinedload(Rental.tool),
            joinedload(Deposit.rental).joinedload(Rental.customer)
        ).order_by(Deposit.payment_date.desc()).all()
        return render_template('deposits/list.html', deposits=deposits)
    except SQLAlchemyError as e:
        flash('加载押金列表失败，请稍后重试', 'error')
        return render_template('deposits/list.html', deposits=[])

@main.route('/deposits/collect/<int:rental_id>', methods=['GET', 'POST'])
def collect_deposit(rental_id):
    rental = Rental.query.get_or_404(rental_id)
    
    if request.method == 'POST':
        try:
            amount = safe_float(request.form.get('amount', 0))
            
            valid, msg, amount = validate_positive_number(amount, '收取金额')
            if not valid:
                flash(msg, 'error')
                return redirect(url_for('main.collect_deposit', rental_id=rental_id))
            
            payment_date_str = request.form.get('payment_date', '')
            payment_date = parse_datetime(payment_date_str)
            if not payment_date:
                payment_date = datetime.now()
            
            deposit = Deposit(
                rental_id=rental.id,
                deposit_type='押金收取',
                amount=amount,
                payment_method=request.form.get('payment_method', '').strip(),
                payment_date=payment_date,
                operator=request.form.get('operator', '').strip(),
                remarks=request.form.get('remarks', '').strip()
            )
            
            rental.deposit_paid += amount
            db.session.add(deposit)
            db.session.commit()
            
            flash('押金收取成功！', 'success')
            return redirect(url_for('main.rental_detail', id=rental.id))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('收取押金失败，请稍后重试', 'error')
            return redirect(url_for('main.collect_deposit', rental_id=rental_id))
    
    today = datetime.now().strftime('%Y-%m-%d')
    remaining_deposit = max(0, rental.deposit_amount - rental.deposit_paid)
    return render_template('deposits/collect.html', 
                         rental=rental,
                         today=today,
                         remaining_deposit=remaining_deposit)

@main.route('/damages')
def damages():
    status_filter = request.args.get('status', '全部')
    try:
        query = Damage.query.options(
            joinedload(Damage.rental).joinedload(Rental.tool),
            joinedload(Damage.rental).joinedload(Rental.customer)
        )
        
        if status_filter != '全部' and status_filter in STATUS_OPTIONS['damage']:
            query = query.filter_by(status=status_filter)
        
        damages = query.order_by(Damage.damage_date.desc()).all()
        return render_template('damages/list.html', damages=damages, current_status=status_filter)
    except SQLAlchemyError as e:
        flash('加载损坏记录失败，请稍后重试', 'error')
        return render_template('damages/list.html', damages=[], current_status=status_filter)

@main.route('/damages/add/<int:rental_id>', methods=['GET', 'POST'])
def add_damage(rental_id):
    rental = Rental.query.get_or_404(rental_id)
    
    if request.method == 'POST':
        try:
            compensation_amount = safe_float(request.form.get('compensation_amount', 0))
            
            damage_date_str = request.form.get('damage_date', '')
            damage_date = parse_datetime(damage_date_str)
            if not damage_date:
                damage_date = datetime.now()
            
            damage = Damage(
                rental_id=rental.id,
                tool_id=rental.tool_id,
                damage_date=damage_date,
                damage_type=request.form.get('damage_type', '').strip(),
                damage_description=request.form.get('damage_description', '').strip(),
                damage_level=request.form.get('damage_level', '').strip(),
                responsible_party=request.form.get('responsible_party', '').strip(),
                compensation_amount=compensation_amount,
                operator=request.form.get('operator', '').strip(),
                remarks=request.form.get('remarks', '').strip()
            )
            db.session.add(damage)
            db.session.commit()
            flash('损坏记录添加成功！', 'success')
            return redirect(url_for('main.rental_detail', id=rental.id))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('添加损坏记录失败，请稍后重试', 'error')
            return redirect(url_for('main.add_damage', rental_id=rental_id))
    
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('damages/form.html', 
                         damage=None,
                         rental=rental,
                         today=today)

@main.route('/damages/resolve/<int:id>', methods=['GET', 'POST'])
def resolve_damage(id):
    damage = Damage.query.options(
        joinedload(Damage.rental)
    ).get_or_404(id)
    
    if request.method == 'POST':
        try:
            compensation_paid = safe_float(request.form.get('compensation_paid', 0))
            status = request.form.get('status', '待处理')
            
            damage.compensation_paid = compensation_paid
            damage.status = status
            damage.remarks = request.form.get('remarks', '').strip()
            
            db.session.commit()
            flash('损坏定责处理完成！', 'success')
            return redirect(url_for('main.damages'))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('处理损坏定责失败，请稍后重试', 'error')
            return redirect(url_for('main.resolve_damage', id=id))
    
    return render_template('damages/resolve.html', damage=damage)

@main.route('/maintenances')
def maintenances():
    status_filter = request.args.get('status', '全部')
    try:
        query = Maintenance.query.options(
            joinedload(Maintenance.tool)
        )
        
        if status_filter != '全部' and status_filter in STATUS_OPTIONS['maintenance']:
            query = query.filter_by(status=status_filter)
        
        maintenances = query.order_by(Maintenance.maintenance_date.desc()).all()
        return render_template('maintenances/list.html', 
                             maintenances=maintenances, 
                             current_status=status_filter)
    except SQLAlchemyError as e:
        flash('加载维修记录失败，请稍后重试', 'error')
        return render_template('maintenances/list.html', 
                             maintenances=[], 
                             current_status=status_filter)

@main.route('/maintenances/add', methods=['GET', 'POST'])
def add_maintenance():
    if request.method == 'POST':
        try:
            tool_id = safe_int(request.form.get('tool_id', 0))
            maintenance_cost = safe_float(request.form.get('maintenance_cost', 0))
            
            valid, msg, tool_id = validate_positive_integer(tool_id, '工具')
            if not valid:
                flash('请选择工具', 'error')
                return redirect(url_for('main.add_maintenance'))
            
            tool = Tool.query.filter_by(id=tool_id, is_active=True).first()
            if not tool:
                flash('所选工具不存在', 'error')
                return redirect(url_for('main.add_maintenance'))
            
            maintenance_date_str = request.form.get('maintenance_date', '')
            maintenance_date = parse_datetime(maintenance_date_str)
            if not maintenance_date:
                maintenance_date = datetime.now()
            
            expected_completion_date = None
            expected_str = request.form.get('expected_completion_date', '')
            if expected_str:
                expected_completion_date = parse_datetime(expected_str)
            
            maintenance = Maintenance(
                tool_id=tool_id,
                maintenance_type=request.form.get('maintenance_type', ''),
                maintenance_date=maintenance_date,
                expected_completion_date=expected_completion_date,
                description=request.form.get('description', '').strip(),
                maintenance_cost=maintenance_cost,
                maintenance_company=request.form.get('maintenance_company', '').strip(),
                contact_person=request.form.get('contact_person', '').strip(),
                contact_phone=request.form.get('contact_phone', '').strip(),
                operator=request.form.get('operator', '').strip(),
                remarks=request.form.get('remarks', '').strip()
            )
            
            db.session.add(maintenance)
            
            if tool.status != '维修中':
                tool.status = '维修中'
            
            db.session.commit()
            flash('维修记录添加成功！', 'success')
            return redirect(url_for('main.maintenances'))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('添加维修记录失败，请稍后重试', 'error')
            return redirect(url_for('main.add_maintenance'))
    
    try:
        tools = Tool.query.filter(
            Tool.is_active == True,
            Tool.status.in_(['待维修', '维修中'])
        ).all()
    except SQLAlchemyError as e:
        tools = []
        flash('加载数据失败，请稍后重试', 'error')
    
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('maintenances/form.html', 
                         maintenance=None,
                         tools=tools,
                         today=today)

@main.route('/maintenances/complete/<int:id>', methods=['GET', 'POST'])
def complete_maintenance(id):
    maintenance = Maintenance.query.options(
        joinedload(Maintenance.tool)
    ).get_or_404(id)
    
    if request.method == 'POST':
        try:
            actual_completion_str = request.form.get('actual_completion_date', '')
            actual_completion_date = parse_datetime(actual_completion_str)
            if not actual_completion_date:
                actual_completion_date = datetime.now()
            
            maintenance_cost = safe_float(request.form.get('maintenance_cost', 0))
            
            maintenance.actual_completion_date = actual_completion_date
            maintenance.maintenance_cost = maintenance_cost
            maintenance.status = '已完成'
            maintenance.remarks = request.form.get('remarks', '').strip()
            
            tool = maintenance.tool
            if tool.available_quantity > 0:
                tool.status = '可用'
            else:
                tool.status = '租用中'
            
            db.session.commit()
            flash('维修完成！', 'success')
            return redirect(url_for('main.maintenances'))
            
        except SQLAlchemyError as e:
            db.session.rollback()
            flash('完成维修失败，请稍后重试', 'error')
            return redirect(url_for('main.complete_maintenance', id=id))
    
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('maintenances/complete.html', 
                         maintenance=maintenance,
                         today=today)

@main.route('/statistics')
def statistics():
    try:
        today = datetime.now()
        start_of_month = today.replace(day=1)
        
        total_tools = Tool.query.filter_by(is_active=True).count()
        available_tools = Tool.query.filter_by(is_active=True, status='可用').count()
        rented_tools = Tool.query.filter_by(is_active=True, status='租用中').count()
        maintenance_tools = Tool.query.filter_by(is_active=True, status='维修中').count()
        
        total_customers = Customer.query.filter_by(is_active=True).count()
        
        total_rentals = Rental.query.count()
        monthly_rentals = Rental.query.filter(
            Rental.rental_date >= start_of_month
        ).count()
        active_rentals = Rental.query.filter_by(status='租用中').count()
        
        total_revenue = db.session.query(
            func.sum(Rental.rental_amount)
        ).filter(Rental.status == '已归还').scalar() or 0
        
        monthly_revenue = db.session.query(
            func.sum(Rental.rental_amount)
        ).filter(
            Rental.status == '已归还',
            Rental.rental_date >= start_of_month
        ).scalar() or 0
        
        category_stats = db.session.query(
            Tool.category,
            func.count(Tool.id).label('count'),
            func.avg(Tool.daily_rent).label('avg_rent')
        ).filter(
            Tool.is_active == True
        ).group_by(Tool.category).all()
        
        recent_rentals = Rental.query.options(
            joinedload(Rental.tool),
            joinedload(Rental.customer)
        ).order_by(Rental.rental_date.desc()).limit(20).all()
        
        return render_template('statistics/index.html',
                             total_tools=total_tools,
                             available_tools=available_tools,
                             rented_tools=rented_tools,
                             maintenance_tools=maintenance_tools,
                             total_customers=total_customers,
                             total_rentals=total_rentals,
                             monthly_rentals=monthly_rentals,
                             active_rentals=active_rentals,
                             total_revenue=total_revenue,
                             monthly_revenue=monthly_revenue,
                             category_stats=category_stats,
                             recent_rentals=recent_rentals)
    except SQLAlchemyError as e:
        flash('加载统计数据失败，请稍后重试', 'error')
        return render_template('statistics/index.html',
                             total_tools=0,
                             available_tools=0,
                             rented_tools=0,
                             maintenance_tools=0,
                             total_customers=0,
                             total_rentals=0,
                             monthly_rentals=0,
                             active_rentals=0,
                             total_revenue=0,
                             monthly_revenue=0,
                             category_stats=[],
                             recent_rentals=[])
