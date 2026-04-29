from datetime import datetime, timedelta
from flask import render_template, redirect, url_for, request, flash, jsonify
from flask import Blueprint
from app import db
from app.models import Tool, Customer, Rental, Deposit, ReturnRecord, Damage, Maintenance
from sqlalchemy import func
from sqlalchemy.orm import joinedload

main = Blueprint('main', __name__)

def generate_rental_no():
    today = datetime.now().strftime('%Y%m%d')
    count = Rental.query.filter(Rental.rental_no.like(f'ZL{today}%')).count() + 1
    return f'ZL{today}{count:04d}'

@main.route('/')
def index():
    tool_count = Tool.query.count()
    available_tool_count = Tool.query.filter_by(status='可用').count()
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

def parse_date(date_str):
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None

@main.route('/tools')
def tools():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    
    search = request.args.get('search', '').strip()
    category_filter = request.args.get('category', '')
    status_filter = request.args.get('status', '')
    
    query = Tool.query
    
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
    
    if category_filter:
        query = query.filter_by(category=category_filter)
    
    if status_filter:
        query = query.filter_by(status=status_filter)
    
    query = query.order_by(Tool.update_time.desc(), Tool.create_time.desc())
    
    categories = db.session.query(Tool.category).distinct().order_by(Tool.category).all()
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

@main.route('/tools/<int:id>')
def tool_detail(id):
    tool = Tool.query.get_or_404(id)
    
    rentals = Rental.query.options(
        joinedload(Rental.customer)
    ).filter_by(tool_id=id).order_by(Rental.rental_date.desc()).all()
    
    maintenances = Maintenance.query.filter_by(tool_id=id).order_by(Maintenance.maintenance_date.desc()).all()
    
    total_rentals = len(rentals)
    total_maintenances = len(maintenances)
    total_revenue = sum(r.rental_amount for r in rentals if r.rental_amount)
    total_maintenance_cost = sum(m.maintenance_cost for m in maintenances)
    
    return render_template('tools/detail.html',
                         tool=tool,
                         rentals=rentals,
                         maintenances=maintenances,
                         total_rentals=total_rentals,
                         total_maintenances=total_maintenances,
                         total_revenue=total_revenue,
                         total_maintenance_cost=total_maintenance_cost)

@main.route('/tools/add', methods=['GET', 'POST'])
def add_tool():
    if request.method == 'POST':
        existing_tool = Tool.query.filter_by(tool_code=request.form.get('tool_code')).first()
        if existing_tool:
            flash('工具编号已存在，请使用其他编号！', 'error')
            return redirect(url_for('main.add_tool'))
        
        stock_quantity = int(request.form.get('stock_quantity', 1))
        tool = Tool(
            tool_code=request.form.get('tool_code'),
            tool_name=request.form.get('tool_name'),
            category=request.form.get('category'),
            specification=request.form.get('specification'),
            unit=request.form.get('unit', '台'),
            daily_rent=float(request.form.get('daily_rent', 0)),
            deposit=float(request.form.get('deposit', 0)),
            status=request.form.get('status', '可用'),
            location=request.form.get('location'),
            description=request.form.get('description'),
            
            stock_quantity=stock_quantity,
            available_quantity=stock_quantity,
            
            brand=request.form.get('brand'),
            manufacturer=request.form.get('manufacturer'),
            serial_number=request.form.get('serial_number'),
            
            purchase_date=parse_date(request.form.get('purchase_date')),
            purchase_price=float(request.form.get('purchase_price', 0)) if request.form.get('purchase_price') else None,
            supplier=request.form.get('supplier'),
            warranty_period=request.form.get('warranty_period'),
            
            maintenance_cycle_days=int(request.form.get('maintenance_cycle_days', 90)) if request.form.get('maintenance_cycle_days') else 90,
            image_url=request.form.get('image_url')
        )
        db.session.add(tool)
        db.session.commit()
        flash('工具添加成功！', 'success')
        return redirect(url_for('main.tool_detail', id=tool.id))
    return render_template('tools/form.html', tool=None)

@main.route('/tools/edit/<int:id>', methods=['GET', 'POST'])
def edit_tool(id):
    tool = Tool.query.get_or_404(id)
    if request.method == 'POST':
        new_code = request.form.get('tool_code')
        if new_code != tool.tool_code:
            existing_tool = Tool.query.filter_by(tool_code=new_code).first()
            if existing_tool:
                flash('工具编号已存在，请使用其他编号！', 'error')
                return redirect(url_for('main.edit_tool', id=id))
        
        tool.tool_code = new_code
        tool.tool_name = request.form.get('tool_name')
        tool.category = request.form.get('category')
        tool.specification = request.form.get('specification')
        tool.unit = request.form.get('unit', '台')
        tool.daily_rent = float(request.form.get('daily_rent', 0))
        tool.deposit = float(request.form.get('deposit', 0))
        tool.status = request.form.get('status', '可用')
        tool.location = request.form.get('location')
        tool.description = request.form.get('description')
        
        new_stock = int(request.form.get('stock_quantity', 1))
        if new_stock != tool.stock_quantity:
            stock_diff = new_stock - tool.stock_quantity
            tool.available_quantity = max(0, tool.available_quantity + stock_diff)
            tool.stock_quantity = new_stock
        
        tool.brand = request.form.get('brand')
        tool.manufacturer = request.form.get('manufacturer')
        tool.serial_number = request.form.get('serial_number')
        
        tool.purchase_date = parse_date(request.form.get('purchase_date'))
        tool.purchase_price = float(request.form.get('purchase_price', 0)) if request.form.get('purchase_price') else None
        tool.supplier = request.form.get('supplier')
        tool.warranty_period = request.form.get('warranty_period')
        
        tool.maintenance_cycle_days = int(request.form.get('maintenance_cycle_days', 90)) if request.form.get('maintenance_cycle_days') else 90
        tool.image_url = request.form.get('image_url')
        
        db.session.commit()
        flash('工具信息更新成功！', 'success')
        return redirect(url_for('main.tool_detail', id=tool.id))
    return render_template('tools/form.html', tool=tool)

@main.route('/tools/delete/<int:id>', methods=['POST'])
def delete_tool(id):
    tool = Tool.query.get_or_404(id)
    if tool.rentals.count() > 0:
        flash('该工具已有租用记录，无法删除！', 'error')
        return redirect(url_for('main.tool_detail', id=id))
    db.session.delete(tool)
    db.session.commit()
    flash('工具删除成功！', 'success')
    return redirect(url_for('main.tools'))

@main.route('/customers')
def customers():
    customers = Customer.query.all()
    return render_template('customers/list.html', customers=customers)

@main.route('/customers/add', methods=['GET', 'POST'])
def add_customer():
    if request.method == 'POST':
        customer = Customer(
            customer_name=request.form.get('customer_name'),
            phone=request.form.get('phone'),
            id_card=request.form.get('id_card'),
            address=request.form.get('address'),
            contact_person=request.form.get('contact_person')
        )
        db.session.add(customer)
        db.session.commit()
        flash('客户添加成功！', 'success')
        return redirect(url_for('main.customers'))
    return render_template('customers/form.html', customer=None)

@main.route('/customers/edit/<int:id>', methods=['GET', 'POST'])
def edit_customer(id):
    customer = Customer.query.get_or_404(id)
    if request.method == 'POST':
        customer.customer_name = request.form.get('customer_name')
        customer.phone = request.form.get('phone')
        customer.id_card = request.form.get('id_card')
        customer.address = request.form.get('address')
        customer.contact_person = request.form.get('contact_person')
        db.session.commit()
        flash('客户信息更新成功！', 'success')
        return redirect(url_for('main.customers'))
    return render_template('customers/form.html', customer=customer)

@main.route('/rentals')
def rentals():
    status_filter = request.args.get('status', '全部')
    query = Rental.query.options(
        joinedload(Rental.tool),
        joinedload(Rental.customer)
    )
    if status_filter != '全部':
        query = query.filter_by(status=status_filter)
    rentals = query.order_by(Rental.rental_date.desc()).all()
    return render_template('rentals/list.html', rentals=rentals, current_status=status_filter)

@main.route('/rentals/add', methods=['GET', 'POST'])
def add_rental():
    if request.method == 'POST':
        tool_id = request.form.get('tool_id')
        tool = Tool.query.get(tool_id)
        
        if not tool or tool.status != '可用':
            flash('所选工具不可用！', 'error')
            return redirect(url_for('main.add_rental'))
        
        customer_id = request.form.get('customer_id')
        customer = Customer.query.get(customer_id)
        
        if not customer:
            flash('请选择有效的客户！', 'error')
            return redirect(url_for('main.add_rental'))
        
        rental_quantity = int(request.form.get('rental_quantity', 1))
        rental_date = datetime.strptime(request.form.get('rental_date'), '%Y-%m-%d')
        expected_return_date = None
        if request.form.get('expected_return_date'):
            expected_return_date = datetime.strptime(request.form.get('expected_return_date'), '%Y-%m-%d')
        
        rental = Rental(
            rental_no=generate_rental_no(),
            tool_id=tool_id,
            customer_id=customer_id,
            rental_quantity=rental_quantity,
            rental_date=rental_date,
            expected_return_date=expected_return_date,
            daily_rent=tool.daily_rent,
            deposit_amount=tool.deposit * rental_quantity,
            operator=request.form.get('operator'),
            remarks=request.form.get('remarks')
        )
        
        db.session.add(rental)
        
        tool.status = '租用中'
        
        db.session.commit()
        flash('租用登记成功！', 'success')
        return redirect(url_for('main.rentals'))
    
    available_tools = Tool.query.filter_by(status='可用').all()
    customers = Customer.query.all()
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('rentals/form.html', 
                         rental=None,
                         available_tools=available_tools,
                         customers=customers,
                         today=today)

@main.route('/rentals/<int:id>')
def rental_detail(id):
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

@main.route('/rentals/return/<int:id>', methods=['GET', 'POST'])
def return_tool(id):
    rental = Rental.query.options(
        joinedload(Rental.tool),
        joinedload(Rental.customer)
    ).get_or_404(id)
    
    if rental.status != '租用中':
        flash('该租用已处理完毕！', 'error')
        return redirect(url_for('main.rental_detail', id=id))
    
    if request.method == 'POST':
        return_date = datetime.strptime(request.form.get('return_date'), '%Y-%m-%d')
        return_quantity = int(request.form.get('return_quantity', 1))
        return_status = request.form.get('return_status', '正常')
        inspection_results = request.form.get('inspection_results')
        
        rental_days = (return_date - rental.rental_date).days
        if rental_days < 1:
            rental_days = 1
        
        rental_amount = rental.daily_rent * rental_days * rental_quantity
        additional_charges = float(request.form.get('additional_charges', 0))
        total_amount = rental_amount + additional_charges
        deposit_refund = float(request.form.get('deposit_refund', 0))
        
        return_record = ReturnRecord(
            rental_id=rental.id,
            return_date=return_date,
            return_quantity=return_quantity,
            return_status=return_status,
            inspection_results=inspection_results,
            rental_days=rental_days,
            rental_amount=rental_amount,
            additional_charges=additional_charges,
            total_amount=total_amount,
            deposit_refund=deposit_refund,
            operator=request.form.get('operator'),
            remarks=request.form.get('remarks')
        )
        
        rental.actual_return_date = return_date
        rental.rental_amount = rental_amount
        rental.status = '已归还'
        
        tool = rental.tool
        if return_status == '正常':
            tool.status = '可用'
        elif return_status == '损坏':
            tool.status = '待维修'
        
        db.session.add(return_record)
        db.session.commit()
        
        flash('工具归还成功！', 'success')
        return redirect(url_for('main.rental_detail', id=id))
    
    today = datetime.now().strftime('%Y-%m-%d')
    rental_days = (datetime.now() - rental.rental_date).days
    if rental_days < 1:
        rental_days = 1
    estimated_amount = rental.daily_rent * rental_days * rental.rental_quantity
    
    return render_template('rentals/return.html',
                         rental=rental,
                         today=today,
                         estimated_days=rental_days,
                         estimated_amount=estimated_amount)

@main.route('/deposits')
def deposits():
    deposits = Deposit.query.options(
        joinedload(Deposit.rental).joinedload(Rental.tool),
        joinedload(Deposit.rental).joinedload(Rental.customer)
    ).order_by(Deposit.payment_date.desc()).all()
    return render_template('deposits/list.html', deposits=deposits)

@main.route('/deposits/collect/<int:rental_id>', methods=['GET', 'POST'])
def collect_deposit(rental_id):
    rental = Rental.query.get_or_404(rental_id)
    
    if request.method == 'POST':
        deposit = Deposit(
            rental_id=rental.id,
            deposit_type='押金收取',
            amount=float(request.form.get('amount')),
            payment_method=request.form.get('payment_method'),
            payment_date=datetime.strptime(request.form.get('payment_date'), '%Y-%m-%d'),
            operator=request.form.get('operator'),
            remarks=request.form.get('remarks')
        )
        
        rental.deposit_paid += deposit.amount
        db.session.add(deposit)
        db.session.commit()
        
        flash('押金收取成功！', 'success')
        return redirect(url_for('main.rental_detail', id=rental.id))
    
    today = datetime.now().strftime('%Y-%m-%d')
    remaining_deposit = rental.deposit_amount - rental.deposit_paid
    return render_template('deposits/collect.html', 
                         rental=rental,
                         today=today,
                         remaining_deposit=remaining_deposit)

@main.route('/damages')
def damages():
    status_filter = request.args.get('status', '全部')
    query = Damage.query.options(
        joinedload(Damage.rental).joinedload(Rental.tool),
        joinedload(Damage.rental).joinedload(Rental.customer)
    )
    if status_filter != '全部':
        query = query.filter_by(status=status_filter)
    damages = query.order_by(Damage.damage_date.desc()).all()
    return render_template('damages/list.html', damages=damages, current_status=status_filter)

@main.route('/damages/add/<int:rental_id>', methods=['GET', 'POST'])
def add_damage(rental_id):
    rental = Rental.query.get_or_404(rental_id)
    
    if request.method == 'POST':
        damage = Damage(
            rental_id=rental.id,
            tool_id=rental.tool_id,
            damage_date=datetime.strptime(request.form.get('damage_date'), '%Y-%m-%d'),
            damage_type=request.form.get('damage_type'),
            damage_description=request.form.get('damage_description'),
            damage_level=request.form.get('damage_level'),
            responsible_party=request.form.get('responsible_party'),
            compensation_amount=float(request.form.get('compensation_amount', 0)),
            operator=request.form.get('operator'),
            remarks=request.form.get('remarks')
        )
        db.session.add(damage)
        db.session.commit()
        flash('损坏记录添加成功！', 'success')
        return redirect(url_for('main.rental_detail', id=rental.id))
    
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
        damage.compensation_paid = float(request.form.get('compensation_paid', 0))
        damage.status = request.form.get('status')
        damage.remarks = request.form.get('remarks')
        db.session.commit()
        flash('损坏定责处理完成！', 'success')
        return redirect(url_for('main.damages'))
    
    return render_template('damages/resolve.html', damage=damage)

@main.route('/maintenances')
def maintenances():
    status_filter = request.args.get('status', '全部')
    query = Maintenance.query.options(
        joinedload(Maintenance.tool)
    )
    if status_filter != '全部':
        query = query.filter_by(status=status_filter)
    maintenances = query.order_by(Maintenance.maintenance_date.desc()).all()
    return render_template('maintenances/list.html', maintenances=maintenances, current_status=status_filter)

@main.route('/maintenances/add', methods=['GET', 'POST'])
def add_maintenance():
    if request.method == 'POST':
        maintenance = Maintenance(
            tool_id=request.form.get('tool_id'),
            maintenance_type=request.form.get('maintenance_type'),
            maintenance_date=datetime.strptime(request.form.get('maintenance_date'), '%Y-%m-%d'),
            expected_completion_date=datetime.strptime(request.form.get('expected_completion_date'), '%Y-%m-%d') if request.form.get('expected_completion_date') else None,
            description=request.form.get('description'),
            maintenance_cost=float(request.form.get('maintenance_cost', 0)),
            maintenance_company=request.form.get('maintenance_company'),
            contact_person=request.form.get('contact_person'),
            contact_phone=request.form.get('contact_phone'),
            operator=request.form.get('operator'),
            remarks=request.form.get('remarks')
        )
        db.session.add(maintenance)
        
        tool = Tool.query.get(request.form.get('tool_id'))
        if tool:
            tool.status = '维修中'
        
        db.session.commit()
        flash('维修记录添加成功！', 'success')
        return redirect(url_for('main.maintenances'))
    
    tools = Tool.query.filter(Tool.status.in_(['待维修', '维修中'])).all()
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
        maintenance.actual_completion_date = datetime.strptime(request.form.get('actual_completion_date'), '%Y-%m-%d')
        maintenance.maintenance_cost = float(request.form.get('maintenance_cost', 0))
        maintenance.status = '已完成'
        maintenance.remarks = request.form.get('remarks')
        
        tool = maintenance.tool
        tool.status = '可用'
        
        db.session.commit()
        flash('维修完成！', 'success')
        return redirect(url_for('main.maintenances'))
    
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('maintenances/complete.html', 
                         maintenance=maintenance,
                         today=today)

@main.route('/statistics')
def statistics():
    today = datetime.now()
    start_of_month = today.replace(day=1)
    
    total_tools = Tool.query.count()
    available_tools = Tool.query.filter_by(status='可用').count()
    rented_tools = Tool.query.filter_by(status='租用中').count()
    maintenance_tools = Tool.query.filter_by(status='维修中').count()
    
    total_customers = Customer.query.count()
    
    total_rentals = Rental.query.count()
    monthly_rentals = Rental.query.filter(Rental.rental_date >= start_of_month).count()
    active_rentals = Rental.query.filter_by(status='租用中').count()
    
    total_revenue = db.session.query(func.sum(Rental.rental_amount)).filter(
        Rental.status == '已归还'
    ).scalar() or 0
    monthly_revenue = db.session.query(func.sum(Rental.rental_amount)).filter(
        Rental.status == '已归还',
        Rental.rental_date >= start_of_month
    ).scalar() or 0
    
    category_stats = db.session.query(
        Tool.category,
        func.count(Tool.id).label('count'),
        func.avg(Tool.daily_rent).label('avg_rent')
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
