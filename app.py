"""水厂智慧管理平台 - Flask 主应用"""
import os
from datetime import datetime, date, timedelta
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, jsonify, abort, send_file,
)
from flask_login import (
    LoginManager, login_user, logout_user, login_required, current_user,
)
from werkzeug.security import generate_password_hash
from sqlalchemy import func, extract

from config import Config
from models import db, User, WaterQualityRecord, WaterQualityStandard
from models import DeviceCategory, Device, DeviceMaintenance
from models import ProductionRecord, EnergyConsumption, ShiftSchedule
from models import AlarmRule, AlarmRecord, OperationLog, SystemConfig

# ========== 初始化 ==========

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "请先登录系统"


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ========== 装饰器 ==========

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if current_user.role != "admin":
            flash("无权限执行此操作", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return decorated


# ========== 上下文处理器 ==========

@app.context_processor
def inject_globals():
    pending_alarms = AlarmRecord.query.filter_by(status="pending").count()
    return {
        "now": datetime.now(),
        "pending_alarms": pending_alarms,
    }


@app.context_processor
def inject_now():
    """所有模板可用当前时间"""
    return {"now": datetime.now()}


# ========== 登录/注销 ==========

@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            if not user.is_active:
                flash("该账号已被停用", "danger")
                return render_template("login.html")
            login_user(user)
            # 记录登录日志
            log = OperationLog(
                username=user.username, real_name=user.real_name,
                action="用户登录", detail=f"用户 {user.real_name} 登录系统",
                ip_address=request.remote_addr or "127.0.0.1",
            )
            db.session.add(log)
            db.session.commit()
            flash(f"欢迎回来，{user.real_name}！", "success")
            return redirect(url_for("dashboard"))
        else:
            flash("用户名或密码错误", "danger")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("已退出登录", "info")
    return redirect(url_for("login"))


@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        old_pwd = request.form.get("old_password", "")
        new_pwd = request.form.get("new_password", "")
        confirm_pwd = request.form.get("confirm_password", "")

        if not current_user.check_password(old_pwd):
            flash("原密码错误", "danger")
        elif new_pwd != confirm_pwd:
            flash("两次输入的新密码不一致", "danger")
        elif len(new_pwd) < 6:
            flash("新密码长度不能少于 6 位", "danger")
        else:
            current_user.set_password(new_pwd)
            db.session.commit()
            flash("密码修改成功", "success")
            return redirect(url_for("dashboard"))

    return render_template("change_password.html")


# ========== 仪表盘 ==========

@app.route("/")
@app.route("/dashboard")
@login_required
def dashboard():
    today = date.today()

    # 当日产水量
    today_prod = ProductionRecord.query.filter(
        ProductionRecord.record_date == today
    ).first()
    daily_output = today_prod.outlet_flow if today_prod else 0

    # 当月累计产量
    month_start = today.replace(day=1)
    month_prod = ProductionRecord.query.filter(
        ProductionRecord.record_date >= month_start,
        ProductionRecord.record_date <= today,
    ).with_entities(func.sum(ProductionRecord.outlet_flow)).scalar() or 0

    # 出厂水质合格率（最近30天）
    month_ago = today - timedelta(days=30)
    recent_quality = WaterQualityRecord.query.filter(
        WaterQualityRecord.point_name == "出厂水",
        WaterQualityRecord.monitor_time >= month_ago,
    ).all()
    total_samples = len(recent_quality)
    qualified = sum(
        1 for r in recent_quality
        if r.turbidity is not None and r.turbidity <= 1.0
        and r.ph_value is not None and 6.5 <= r.ph_value <= 8.5
        and r.residual_chlorine is not None and 0.3 <= r.residual_chlorine <= 4.0
    ) if total_samples > 0 else 0
    quality_rate = round(qualified / total_samples * 100, 1) if total_samples > 0 else 0

    # 设备完好率
    total_devices = Device.query.count()
    fault_devices = Device.query.filter(Device.status.in_(["fault", "maintenance"])).count()
    device_rate = round((total_devices - fault_devices) / total_devices * 100, 1) if total_devices > 0 else 0

    # 今日能耗
    today_energy = EnergyConsumption.query.filter(
        EnergyConsumption.record_date == today
    ).first()
    today_power = today_energy.total_power if today_energy else 0

    # 单位处理成本（最近一条）
    last_cost = EnergyConsumption.query.order_by(EnergyConsumption.record_date.desc()).first()
    unit_cost = last_cost.total_cost if last_cost else 0

    # 待处理报警
    pending_count = AlarmRecord.query.filter_by(status="pending").count()

    # 最近水质趋势（出厂水，最近10条）
    quality_trend = WaterQualityRecord.query.filter_by(point_name="出厂水").order_by(
        WaterQualityRecord.monitor_time.desc()
    ).limit(10).all()
    quality_trend.reverse()

    # 设备状态分布
    device_status_counts = db.session.query(
        Device.status, func.count(Device.id)
    ).group_by(Device.status).all()
    status_map = {"running": "运行", "stopped": "停机", "fault": "故障", "maintenance": "维修"}
    device_status_data = {
        status_map.get(s, s): c for s, c in device_status_counts
    }

    # 最近报警
    recent_alarms = AlarmRecord.query.order_by(
        AlarmRecord.created_at.desc()
    ).limit(8).all()

    return render_template("dashboard.html",
        daily_output=round(daily_output, 0),
        month_output=round(month_prod, 0),
        quality_rate=quality_rate,
        device_rate=device_rate,
        today_power=round(today_power, 0),
        unit_cost=unit_cost,
        pending_alarms=pending_count,
        quality_trend=quality_trend,
        device_status_data=device_status_data,
        recent_alarms=recent_alarms,
    )


# ========== 水质监测 ==========

@app.route("/water")
@login_required
def water_list():
    page = request.args.get("page", 1, type=int)
    point = request.args.get("point", "")
    indicator = request.args.get("indicator", "")

    query = WaterQualityRecord.query
    if point:
        query = query.filter(WaterQualityRecord.point_name == point)
    query = query.order_by(WaterQualityRecord.monitor_time.desc())

    pagination = query.paginate(page=page, per_page=20)
    records = pagination.items

    points = db.session.query(WaterQualityRecord.point_name).distinct().all()
    points = [p[0] for p in points]

    return render_template("water/list.html",
        records=records, pagination=pagination,
        points=points, point=point, indicator=indicator,
    )


@app.route("/water/add", methods=["GET", "POST"])
@login_required
def water_add():
    if request.method == "POST":
        record = WaterQualityRecord(
            point_name=request.form.get("point_name"),
            ph_value=float(request.form.get("ph_value", 0)) or None,
            turbidity=float(request.form.get("turbidity", 0)) or None,
            residual_chlorine=float(request.form.get("residual_chlorine", 0)) or None,
            cod=float(request.form.get("cod", 0)) or None,
            ammonia_nitrogen=float(request.form.get("ammonia_nitrogen", 0)) or None,
            total_bacteria=int(request.form.get("total_bacteria", 0)) or None,
            monitor_time=datetime.strptime(
                request.form.get("monitor_time"), "%Y-%m-%dT%H:%M"
            ) if request.form.get("monitor_time") else datetime.now(),
            create_by=current_user.real_name,
        )
        db.session.add(record)
        db.session.commit()

        op = OperationLog(username=current_user.username, real_name=current_user.real_name,
                          action="新增水质记录", detail=f"在 {record.point_name} 新增水质监测记录",
                          ip_address=request.remote_addr or "127.0.0.1")
        db.session.add(op)
        flash("水质记录添加成功", "success")
        return redirect(url_for("water_list"))

    return render_template("water/add.html", now=datetime.now())


@app.route("/water/edit/<int:record_id>", methods=["GET", "POST"])
@login_required
def water_edit(record_id):
    record = db.session.get(WaterQualityRecord, record_id)
    if not record:
        abort(404)

    if request.method == "POST":
        record.point_name = request.form.get("point_name")
        record.ph_value = float(request.form.get("ph_value", 0)) or None
        record.turbidity = float(request.form.get("turbidity", 0)) or None
        record.residual_chlorine = float(request.form.get("residual_chlorine", 0)) or None
        record.cod = float(request.form.get("cod", 0)) or None
        record.ammonia_nitrogen = float(request.form.get("ammonia_nitrogen", 0)) or None
        record.total_bacteria = int(request.form.get("total_bacteria", 0)) or None
        if request.form.get("monitor_time"):
            record.monitor_time = datetime.strptime(request.form.get("monitor_time"), "%Y-%m-%dT%H:%M")
        db.session.commit()
        flash("水质记录更新成功", "success")
        return redirect(url_for("water_list"))

    return render_template("water/edit.html", record=record)


@app.route("/water/delete/<int:record_id>", methods=["POST"])
@login_required
def water_delete(record_id):
    record = db.session.get(WaterQualityRecord, record_id)
    if not record:
        abort(404)
    db.session.delete(record)
    db.session.commit()
    flash("水质记录已删除", "success")
    return redirect(url_for("water_list"))


@app.route("/water/trend")
@login_required
def water_trend():
    point = request.args.get("point", "出厂水")
    indicator = request.args.get("indicator", "turbidity")
    days = request.args.get("days", 30, type=int)

    start_date = date.today() - timedelta(days=days)
    records = WaterQualityRecord.query.filter(
        WaterQualityRecord.point_name == point,
        WaterQualityRecord.monitor_time >= start_date,
    ).order_by(WaterQualityRecord.monitor_time.asc()).all()

    labels = [r.monitor_time.strftime("%m-%d %H:%M") for r in records]
    values = [getattr(r, indicator, None) for r in records]

    indicator_names = {
        "ph_value": "pH 值", "turbidity": "浊度 (NTU)",
        "residual_chlorine": "余氯 (mg/L)", "cod": "COD (mg/L)",
        "ammonia_nitrogen": "氨氮 (mg/L)", "total_bacteria": "菌落总数 (CFU/mL)",
    }

    # 获取标准范围
    std = WaterQualityStandard.query.filter_by(indicator=indicator).first()

    return jsonify({
        "labels": labels,
        "values": values,
        "indicator_name": indicator_names.get(indicator, indicator),
        "min_value": std.min_value if std else None,
        "max_value": std.max_value if std else None,
    })


@app.route("/water/standards")
@login_required
def water_standards():
    standards = WaterQualityStandard.query.all()
    return render_template("water/standards.html", standards=standards)


@app.route("/water/standards/edit/<int:std_id>", methods=["GET", "POST"])
@login_required
@admin_required
def water_standards_edit(std_id):
    std = db.session.get(WaterQualityStandard, std_id)
    if not std:
        abort(404)
    if request.method == "POST":
        std.min_value = float(request.form.get("min_value", 0)) or None
        std.max_value = float(request.form.get("max_value", 0)) or None
        std.standard = request.form.get("standard")
        db.session.commit()
        flash("标准配置已更新", "success")
        return redirect(url_for("water_standards"))
    return render_template("water/standards_edit.html", std=std)


# ========== 设备管理 ==========

@app.route("/devices")
@login_required
def device_list():
    category_id = request.args.get("category", 0, type=int)
    status_filter = request.args.get("status", "")

    query = Device.query
    if category_id:
        query = query.filter(Device.category_id == category_id)
    if status_filter:
        query = query.filter(Device.status == status_filter)
    devices = query.order_by(Device.id).all()

    categories = DeviceCategory.query.all()
    return render_template("devices/list.html",
        devices=devices, categories=categories,
        selected_category=category_id, selected_status=status_filter,
    )


@app.route("/devices/<int:device_id>")
@login_required
def device_detail(device_id):
    device = db.session.get(Device, device_id)
    if not device:
        abort(404)
    maintenances = DeviceMaintenance.query.filter_by(
        device_code=device.device_code
    ).order_by(DeviceMaintenance.maintenance_date.desc()).all()
    return render_template("devices/detail.html",
        device=device, maintenances=maintenances)


@app.route("/devices/add", methods=["GET", "POST"])
@login_required
@admin_required
def device_add():
    if request.method == "POST":
        device = Device(
            device_code=request.form.get("device_code"),
            device_name=request.form.get("device_name"),
            category_id=int(request.form.get("category_id", 0)),
            model=request.form.get("model", ""),
            location=request.form.get("location", ""),
            status=request.form.get("status", "running"),
            manufacturer=request.form.get("manufacturer", ""),
            remark=request.form.get("remark", ""),
        )
        if request.form.get("install_date"):
            device.install_date = datetime.strptime(
                request.form.get("install_date"), "%Y-%m-%d").date()
        db.session.add(device)
        db.session.commit()
        flash("设备添加成功", "success")
        return redirect(url_for("device_list"))

    categories = DeviceCategory.query.all()
    return render_template("devices/add.html", categories=categories)


@app.route("/devices/edit/<int:device_id>", methods=["GET", "POST"])
@login_required
@admin_required
def device_edit(device_id):
    device = db.session.get(Device, device_id)
    if not device:
        abort(404)

    if request.method == "POST":
        device.device_code = request.form.get("device_code")
        device.device_name = request.form.get("device_name")
        device.category_id = int(request.form.get("category_id", 0))
        device.model = request.form.get("model", "")
        device.location = request.form.get("location", "")
        device.status = request.form.get("status", "running")
        device.manufacturer = request.form.get("manufacturer", "")
        device.remark = request.form.get("remark", "")
        if request.form.get("install_date"):
            device.install_date = datetime.strptime(
                request.form.get("install_date"), "%Y-%m-%d").date()
        db.session.commit()
        flash("设备信息已更新", "success")
        return redirect(url_for("device_list"))

    categories = DeviceCategory.query.all()
    return render_template("devices/edit.html", device=device, categories=categories)


@app.route("/devices/delete/<int:device_id>", methods=["POST"])
@login_required
@admin_required
def device_delete(device_id):
    device = db.session.get(Device, device_id)
    if not device:
        abort(404)
    db.session.delete(device)
    db.session.commit()
    flash("设备已删除", "success")
    return redirect(url_for("device_list"))


@app.route("/devices/categories")
@login_required
def device_categories():
    categories = DeviceCategory.query.all()
    return render_template("devices/categories.html", categories=categories)


@app.route("/devices/categories/add", methods=["POST"])
@login_required
@admin_required
def device_category_add():
    cat = DeviceCategory(
        name=request.form.get("name"),
        code=request.form.get("code"),
        description=request.form.get("description", ""),
    )
    db.session.add(cat)
    db.session.commit()
    flash("分类添加成功", "success")
    return redirect(url_for("device_categories"))


@app.route("/devices/maintenance/<device_code>")
@login_required
def device_maintenance(device_code):
    records = DeviceMaintenance.query.filter_by(device_code=device_code).order_by(
        DeviceMaintenance.maintenance_date.desc()).all()
    device = Device.query.filter_by(device_code=device_code).first()
    return render_template("devices/maintenance.html",
        records=records, device=device)


@app.route("/devices/maintenance/add", methods=["POST"])
@login_required
def device_maintenance_add():
    record = DeviceMaintenance(
        device_code=request.form.get("device_code"),
        device_name=request.form.get("device_name"),
        maintenance_type=request.form.get("maintenance_type"),
        description=request.form.get("description", ""),
        maintenance_person=current_user.real_name,
        cost=float(request.form.get("cost", 0)),
        remark=request.form.get("remark", ""),
    )
    if request.form.get("maintenance_date"):
        record.maintenance_date = datetime.strptime(
            request.form.get("maintenance_date"), "%Y-%m-%d").date()
    db.session.add(record)
    db.session.commit()
    flash("维护记录已添加", "success")
    return redirect(request.referrer or url_for("device_list"))


# ========== 生产运行 ==========

@app.route("/production")
@login_required
def production_list():
    page = request.args.get("page", 1, type=int)
    team = request.args.get("team", "")
    query = ProductionRecord.query
    if team:
        query = query.filter(ProductionRecord.team == team)
    records = query.order_by(ProductionRecord.record_date.desc()).paginate(
        page=page, per_page=20)
    teams = db.session.query(ProductionRecord.team).distinct().all()
    teams = [t[0] for t in teams]
    return render_template("production/list.html",
        records=records, teams=teams, selected_team=team)


@app.route("/production/add", methods=["GET", "POST"])
@login_required
def production_add():
    if request.method == "POST":
        record = ProductionRecord(
            record_date=datetime.strptime(
                request.form.get("record_date"), "%Y-%m-%d").date(),
            shift=request.form.get("shift"),
            team=request.form.get("team"),
            inlet_flow=float(request.form.get("inlet_flow", 0)) or None,
            outlet_flow=float(request.form.get("outlet_flow", 0)) or None,
            pac_dosage=float(request.form.get("pac_dosage", 0)) or None,
            pam_dosage=float(request.form.get("pam_dosage", 0)) or None,
            chlorine_dosage=float(request.form.get("chlorine_dosage", 0)) or None,
            power_consumption=float(request.form.get("power_consumption", 0)) or None,
            operator=current_user.real_name,
            remark=request.form.get("remark", ""),
        )
        db.session.add(record)
        db.session.commit()
        flash("运行记录添加成功", "success")
        return redirect(url_for("production_list"))
    return render_template("production/add.html")


@app.route("/production/delete/<int:record_id>", methods=["POST"])
@login_required
def production_delete(record_id):
    record = db.session.get(ProductionRecord, record_id)
    if not record:
        abort(404)
    db.session.delete(record)
    db.session.commit()
    flash("记录已删除", "success")
    return redirect(url_for("production_list"))


@app.route("/production/energy")
@login_required
def production_energy():
    days = request.args.get("days", 30, type=int)
    start_date = date.today() - timedelta(days=days)
    records = EnergyConsumption.query.filter(
        EnergyConsumption.record_date >= start_date
    ).order_by(EnergyConsumption.record_date.asc()).all()
    return render_template("production/energy.html", records=records)


@app.route("/production/energy/data")
@login_required
def production_energy_data():
    days = request.args.get("days", 30, type=int)
    start_date = date.today() - timedelta(days=days)
    records = EnergyConsumption.query.filter(
        EnergyConsumption.record_date >= start_date
    ).order_by(EnergyConsumption.record_date.asc()).all()
    return jsonify({
        "labels": [r.record_date.strftime("%m-%d") for r in records],
        "power": [r.total_power for r in records],
        "unit_power": [r.unit_power for r in records],
        "cost": [r.total_cost for r in records],
        "output": [r.daily_output for r in records],
    })


@app.route("/production/shift")
@login_required
def production_shift():
    month = request.args.get("month", datetime.now().strftime("%Y-%m"))
    try:
        year, mon = month.split("-")
        year, mon = int(year), int(mon)
    except ValueError:
        year, mon = datetime.now().year, datetime.now().month

    start = date(year, mon, 1)
    if mon == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, mon + 1, 1)

    schedules = ShiftSchedule.query.filter(
        ShiftSchedule.schedule_date >= start,
        ShiftSchedule.schedule_date < end,
    ).order_by(ShiftSchedule.schedule_date, ShiftSchedule.id).all()

    # 按天分组
    days_data = {}
    for s in schedules:
        key = s.schedule_date.day
        if key not in days_data:
            days_data[key] = {}
        days_data[key][s.shift] = s

    return render_template("production/shift.html",
        schedules=schedules, days_data=days_data,
        year=year, month=mon, month_str=month,
    )


# ========== 报警管理 ==========

@app.route("/alarms")
@login_required
def alarm_list():
    status = request.args.get("status", "")
    level = request.args.get("level", "")

    query = AlarmRecord.query
    if status:
        query = query.filter(AlarmRecord.status == status)
    if level:
        query = query.filter(AlarmRecord.alarm_level == level)
    records = query.order_by(AlarmRecord.created_at.desc()).all()

    return render_template("alarms/list.html",
        records=records, selected_status=status, selected_level=level)


@app.route("/alarms/handle/<int:alarm_id>", methods=["GET", "POST"])
@login_required
def alarm_handle(alarm_id):
    alarm = db.session.get(AlarmRecord, alarm_id)
    if not alarm:
        abort(404)

    if request.method == "POST":
        action = request.form.get("action", "confirm")
        if action == "confirm":
            alarm.status = "confirmed"
            alarm.confirmed_by = current_user.real_name
            alarm.confirmed_at = datetime.now()
            alarm.handling_note = request.form.get("handling_note", "")
        elif action == "resolve":
            alarm.status = "resolved"
            alarm.handling_note = request.form.get("handling_note", "")
            alarm.resolved_at = datetime.now()
            if not alarm.confirmed_by:
                alarm.confirmed_by = current_user.real_name
                alarm.confirmed_at = datetime.now()
        db.session.commit()
        flash(f"报警已{'确认' if action == 'confirm' else '关闭'}", "success")
        return redirect(url_for("alarm_list"))

    return render_template("alarms/handle.html", alarm=alarm)


@app.route("/alarms/rules")
@login_required
def alarm_rules():
    rules = AlarmRule.query.all()
    return render_template("alarms/rules.html", rules=rules)


@app.route("/alarms/rules/add", methods=["POST"])
@login_required
@admin_required
def alarm_rules_add():
    rule = AlarmRule(
        rule_name=request.form.get("rule_name"),
        alarm_type=request.form.get("alarm_type"),
        alarm_level=request.form.get("alarm_level"),
        condition_desc=request.form.get("condition_desc", ""),
        is_active=1 if request.form.get("is_active") else 0,
    )
    db.session.add(rule)
    db.session.commit()
    flash("报警规则已添加", "success")
    return redirect(url_for("alarm_rules"))


@app.route("/alarms/rules/toggle/<int:rule_id>", methods=["POST"])
@login_required
@admin_required
def alarm_rules_toggle(rule_id):
    rule = db.session.get(AlarmRule, rule_id)
    if rule:
        rule.is_active = not rule.is_active
        db.session.commit()
    return redirect(url_for("alarm_rules"))


# ========== 数据分析 ==========

@app.route("/analysis")
@login_required
def analysis():
    return render_template("analysis/index.html")


@app.route("/analysis/production")
@login_required
def analysis_production():
    days = request.args.get("days", 30, type=int)
    start_date = date.today() - timedelta(days=days)
    records = ProductionRecord.query.filter(
        ProductionRecord.record_date >= start_date
    ).order_by(ProductionRecord.record_date.asc()).all()
    return jsonify({
        "labels": [r.record_date.strftime("%m-%d") for r in records],
        "inlet": [r.inlet_flow for r in records],
        "outlet": [r.outlet_flow for r in records],
        "pac": [r.pac_dosage for r in records],
        "pam": [r.pam_dosage for r in records],
        "power": [r.power_consumption for r in records],
    })


@app.route("/analysis/quality-rate")
@login_required
def analysis_quality_rate():
    days = request.args.get("days", 30, type=int)
    start_date = date.today() - timedelta(days=days)

    # 出水质合格率按月统计
    month_ago = date.today() - timedelta(days=days)
    records = WaterQualityRecord.query.filter(
        WaterQualityRecord.point_name == "出厂水",
        WaterQualityRecord.monitor_time >= month_ago,
    ).all()

    total = len(records)
    ph_ok = sum(1 for r in records if r.ph_value and 6.5 <= r.ph_value <= 8.5) if total > 0 else 0
    turb_ok = sum(1 for r in records if r.turbidity is not None and r.turbidity <= 1.0) if total > 0 else 0
    cl_ok = sum(1 for r in records if r.residual_chlorine and 0.3 <= r.residual_chlorine <= 4.0) if total > 0 else 0
    cod_ok = sum(1 for r in records if r.cod is not None and r.cod <= 15) if total > 0 else 0
    nh_ok = sum(1 for r in records if r.ammonia_nitrogen is not None and r.ammonia_nitrogen <= 0.5) if total > 0 else 0

    return jsonify({
        "indicators": ["pH 值", "浊度", "余氯", "COD", "氨氮"],
        "rates": [
            round(ph_ok / total * 100, 1) if total else 0,
            round(turb_ok / total * 100, 1) if total else 0,
            round(cl_ok / total * 100, 1) if total else 0,
            round(cod_ok / total * 100, 1) if total else 0,
            round(nh_ok / total * 100, 1) if total else 0,
        ],
    })


@app.route("/analysis/device-stats")
@login_required
def analysis_device_stats():
    status_counts = db.session.query(
        Device.status, func.count(Device.id)
    ).group_by(Device.status).all()

    category_counts = db.session.query(
        DeviceCategory.name, func.count(Device.id)
    ).join(Device, Device.category_id == DeviceCategory.id
    ).group_by(DeviceCategory.name).all()

    return jsonify({
        "status_labels": [{"running": "运行", "stopped": "停机", "fault": "故障", "maintenance": "维修"}.get(s, s) for s, _ in status_counts],
        "status_counts": [c for _, c in status_counts],
        "category_labels": [c for c, _ in category_counts],
        "category_counts": [c for _, c in category_counts],
    })


@app.route("/analysis/alarm-stats")
@login_required
def analysis_alarm_stats():
    type_counts = db.session.query(
        AlarmRecord.alarm_type, func.count(AlarmRecord.id)
    ).group_by(AlarmRecord.alarm_type).all()

    level_counts = db.session.query(
        AlarmRecord.alarm_level, func.count(AlarmRecord.id)
    ).group_by(AlarmRecord.alarm_level).all()

    type_map = {"water_quality": "水质报警", "device": "设备报警", "production": "生产报警"}

    return jsonify({
        "type_labels": [type_map.get(t, t) for t, _ in type_counts],
        "type_counts": [c for _, c in type_counts],
        "level_labels": [l for l, _ in level_counts],
        "level_counts": [c for _, c in level_counts],
    })


# ========== 系统管理 ==========

@app.route("/system/users")
@login_required
@admin_required
def system_users():
    users = User.query.all()
    return render_template("system/users.html", users=users)


@app.route("/system/users/add", methods=["GET", "POST"])
@login_required
@admin_required
def system_users_add():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        if User.query.filter_by(username=username).first():
            flash("用户名已存在", "danger")
            return render_template("system/users_add.html")

        user = User(
            username=username,
            real_name=request.form.get("real_name"),
            phone=request.form.get("phone", ""),
            role=request.form.get("role", "user"),
            is_active=1 if request.form.get("is_active") else 0,
        )
        user.set_password(request.form.get("password", "123456"))
        db.session.add(user)
        db.session.commit()
        flash("用户添加成功", "success")
        return redirect(url_for("system_users"))

    return render_template("system/users_add.html")


@app.route("/system/users/edit/<int:user_id>", methods=["GET", "POST"])
@login_required
@admin_required
def system_users_edit(user_id):
    user = db.session.get(User, user_id)
    if not user:
        abort(404)

    if request.method == "POST":
        user.real_name = request.form.get("real_name")
        user.phone = request.form.get("phone", "")
        user.role = request.form.get("role", "user")
        user.is_active = 1 if request.form.get("is_active") else 0
        pwd = request.form.get("password", "")
        if pwd:
            user.set_password(pwd)
        db.session.commit()
        flash("用户信息已更新", "success")
        return redirect(url_for("system_users"))

    return render_template("system/users_edit.html", user=user)


@app.route("/system/users/delete/<int:user_id>", methods=["POST"])
@login_required
@admin_required
def system_users_delete(user_id):
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    if user.id == current_user.id:
        flash("不能删除自己", "danger")
        return redirect(url_for("system_users"))
    db.session.delete(user)
    db.session.commit()
    flash("用户已删除", "success")
    return redirect(url_for("system_users"))


@app.route("/system/logs")
@login_required
@admin_required
def system_logs():
    page = request.args.get("page", 1, type=int)
    pagination = OperationLog.query.order_by(
        OperationLog.created_at.desc()
    ).paginate(page=page, per_page=30)
    return render_template("system/logs.html", pagination=pagination)


# ========== 主入口 ==========

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True, host="0.0.0.0", port=5000)
