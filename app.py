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
from models import AreaWaterUsage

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

import calendar as _calendar

@app.template_global()
def get_weekday(year, month, day):
    """计算某天是星期几（0=周日, 1=周一, ..., 6=周六）"""
    try:
        # Python weekday(): 0=周一..6=周日 → 转为 0=周日..6=周六
        return (date(year, month, day).weekday() + 1) % 7
    except (ValueError, TypeError):
        return 0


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


# ========== 区域用水实时监控 ==========

@app.route("/water-usage")
@login_required
def water_usage():
    """区域用水实时监控页面"""
    areas = db.session.query(AreaWaterUsage.area_name).distinct().order_by(
        AreaWaterUsage.area_name).all()
    areas = [a[0] for a in areas]
    return render_template("water_usage.html", areas=areas)


@app.route("/water-usage/data")
@login_required
def water_usage_data():
    """获取区域用水历史数据（用于图表展示）"""
    area = request.args.get("area", "")
    hours = request.args.get("hours", 24, type=int)

    start_time = datetime.now() - timedelta(hours=hours)

    query = AreaWaterUsage.query.filter(
        AreaWaterUsage.record_time >= start_time
    )
    if area:
        query = query.filter(AreaWaterUsage.area_name == area)

    records = query.order_by(AreaWaterUsage.record_time.asc()).all()

    return jsonify({
        "labels": [r.record_time.strftime("%m-%d %H:%M") for r in records],
        "usage": [r.usage_amount for r in records],
        "flow": [r.flow_rate for r in records],
        "pressure": [r.pressure for r in records],
        "area_name": area or "全部区域",
    })


@app.route("/water-usage/current")
@login_required
def water_usage_current():
    """获取各区域当前最新用水数据"""
    distinct_areas = db.session.query(AreaWaterUsage.area_name).distinct().all()
    result = []
    for (area_name,) in distinct_areas:
        latest = AreaWaterUsage.query.filter_by(area_name=area_name).order_by(
            AreaWaterUsage.record_time.desc()).first()
        if latest:
            result.append({
                "area_name": latest.area_name,
                "usage_amount": latest.usage_amount,
                "flow_rate": latest.flow_rate,
                "pressure": latest.pressure,
                "record_time": latest.record_time.strftime("%H:%M:%S"),
            })
    return jsonify(result)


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
    """水质趋势可视化页面"""
    point = request.args.get("point", "出厂水")
    indicator = request.args.get("indicator", "turbidity")

    points = db.session.query(WaterQualityRecord.point_name).distinct().order_by(
        WaterQualityRecord.point_name).all()
    points = [p[0] for p in points]

    return render_template("analysis/water_trend.html",
        points=points, selected_point=point, selected_indicator=indicator)


@app.route("/water/trend/data")
@login_required
def water_trend_data():
    """水质趋势数据 JSON API"""
    point = request.args.get("point", "出厂水")
    indicator = request.args.get("indicator", "turbidity")
    days = request.args.get("days", 30, type=int)
    all_fields = request.args.get("all_fields", 0, type=int)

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

    # 带异常标记的完整记录（用于数据表格和多指标对比）
    record_list = []
    for r in records:
        val = getattr(r, indicator, None)
        abnormal = False
        if val is not None and std:
            if std.max_value is not None and val > std.max_value:
                abnormal = True
            if std.min_value is not None and val < std.min_value:
                abnormal = True
        record_list.append({
            "monitor_time": r.monitor_time.strftime("%Y-%m-%d %H:%M") if r.monitor_time else "",
            "point_name": r.point_name,
            "ph_value": r.ph_value,
            "turbidity": r.turbidity,
            "residual_chlorine": r.residual_chlorine,
            "cod": r.cod,
            "ammonia_nitrogen": r.ammonia_nitrogen,
            "total_bacteria": r.total_bacteria,
            "_abnormal": abnormal,
        })

    return jsonify({
        "labels": labels,
        "values": values,
        "records": record_list if all_fields else None,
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
        "chemical_cost": [r.chemical_cost for r in records],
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

    # 计算前后月
    if mon == 1:
        prev_year, prev_mon = year - 1, 12
    else:
        prev_year, prev_mon = year, mon - 1
    if mon == 12:
        next_year, next_mon = year + 1, 1
    else:
        next_year, next_mon = year, mon + 1

    days_in_month = _calendar.monthrange(year, mon)[1]

    return render_template("production/shift.html",
        schedules=schedules, days_data=days_data,
        year=year, month=mon, month_str=month,
        prev_month="%04d-%02d" % (prev_year, prev_mon),
        next_month="%04d-%02d" % (next_year, next_mon),
        days_in_month=days_in_month,
        schedule_count=len(schedules),
    )


@app.route("/production/shift/get")
@login_required
def shift_get():
    """获取单条排班记录"""
    date_str = request.args.get("date", "")
    shift = request.args.get("shift", "")
    if not date_str or not shift:
        return jsonify({"success": False, "message": "参数缺失"})

    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"success": False, "message": "日期格式错误"})

    record = ShiftSchedule.query.filter_by(schedule_date=d, shift=shift).first()
    if record:
        return jsonify({
            "id": record.id,
            "schedule_date": record.schedule_date.strftime("%Y-%m-%d"),
            "shift": record.shift,
            "team_name": record.team_name or "",
            "leader": record.leader or "",
            "members": record.members or "",
            "remark": record.remark or "",
        })
    return jsonify({"success": False, "message": "未找到记录"})


@app.route("/production/shift/add", methods=["POST"])
@login_required
def shift_add():
    """新增排班记录"""
    date_str = request.form.get("schedule_date", "")
    shift = request.form.get("shift", "")
    team_name = request.form.get("team_name", "").strip()

    if not date_str or not shift or not team_name:
        return jsonify({"success": False, "message": "请填写完整信息"})

    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"success": False, "message": "日期格式错误"})

    # 检查是否已存在同日期同班次的记录
    existing = ShiftSchedule.query.filter_by(schedule_date=d, shift=shift).first()
    if existing:
        return jsonify({"success": False, "message": "该日期班次已有排班记录"})

    record = ShiftSchedule(
        schedule_date=d,
        shift=shift,
        team_name=team_name,
        leader=request.form.get("leader", "").strip(),
        members=request.form.get("members", "").strip(),
        remark=request.form.get("remark", "").strip(),
    )
    db.session.add(record)
    db.session.commit()

    op = OperationLog(username=current_user.username, real_name=current_user.real_name,
                      action="新增排班", detail=f"{d}/ {shift}/ {team_name}",
                      ip_address=request.remote_addr or "127.0.0.1")
    db.session.add(op)
    db.session.commit()

    return jsonify({"success": True, "id": record.id})


@app.route("/production/shift/edit", methods=["POST"])
@login_required
def shift_edit():
    """编辑排班记录"""
    record_id = request.form.get("schedule_id", 0, type=int)
    record = db.session.get(ShiftSchedule, record_id)
    if not record:
        return jsonify({"success": False, "message": "记录不存在"})

    date_str = request.form.get("schedule_date", "")
    shift = request.form.get("shift", "")
    team_name = request.form.get("team_name", "").strip()

    if not date_str or not shift or not team_name:
        return jsonify({"success": False, "message": "请填写完整信息"})

    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"success": False, "message": "日期格式错误"})

    # 检查同日期同班次冲突（排除自身）
    existing = ShiftSchedule.query.filter(
        ShiftSchedule.id != record_id,
        ShiftSchedule.schedule_date == d,
        ShiftSchedule.shift == shift,
    ).first()
    if existing:
        return jsonify({"success": False, "message": "该日期班次已有其他排班记录"})

    record.schedule_date = d
    record.shift = shift
    record.team_name = team_name
    record.leader = request.form.get("leader", "").strip()
    record.members = request.form.get("members", "").strip()
    record.remark = request.form.get("remark", "").strip()
    db.session.commit()

    op = OperationLog(username=current_user.username, real_name=current_user.real_name,
                      action="编辑排班", detail=f"#{record_id}: {d}/ {shift}/ {team_name}",
                      ip_address=request.remote_addr or "127.0.0.1")
    db.session.add(op)
    db.session.commit()

    return jsonify({"success": True})


@app.route("/production/shift/delete", methods=["POST"])
@login_required
def shift_delete():
    """删除排班记录"""
    record_id = request.form.get("id", 0, type=int)
    record = db.session.get(ShiftSchedule, record_id)
    if not record:
        return jsonify({"success": False, "message": "记录不存在"})

    db.session.delete(record)
    db.session.commit()

    op = OperationLog(username=current_user.username, real_name=current_user.real_name,
                      action="删除排班", detail=f"#{record_id} 排班记录已删除",
                      ip_address=request.remote_addr or "127.0.0.1")
    db.session.add(op)
    db.session.commit()

    return jsonify({"success": True})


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


# ========== 系统配置管理 ==========

@app.route("/system/config")
@login_required
@admin_required
def system_config():
    configs = SystemConfig.query.order_by(SystemConfig.id).all()
    return render_template("system/config.html", configs=configs)


@app.route("/system/config/add", methods=["POST"])
@login_required
@admin_required
def system_config_add():
    key = request.form.get("config_key", "").strip()
    if SystemConfig.query.filter_by(config_key=key).first():
        flash("配置键已存在", "danger")
    else:
        conf = SystemConfig(
            config_key=key,
            config_value=request.form.get("config_value", ""),
            description=request.form.get("description", ""),
        )
        db.session.add(conf)
        db.session.commit()
        flash("配置项已添加", "success")
    return redirect(url_for("system_config"))


@app.route("/system/config/edit/<int:config_id>", methods=["POST"])
@login_required
@admin_required
def system_config_edit(config_id):
    conf = db.session.get(SystemConfig, config_id)
    if conf:
        conf.config_value = request.form.get("config_value", "")
        conf.description = request.form.get("description", "")
        db.session.commit()
        flash("配置项已更新", "success")
    return redirect(url_for("system_config"))


@app.route("/system/config/delete/<int:config_id>", methods=["POST"])
@login_required
@admin_required
def system_config_delete(config_id):
    conf = db.session.get(SystemConfig, config_id)
    if conf:
        db.session.delete(conf)
        db.session.commit()
        flash("配置项已删除", "success")
    return redirect(url_for("system_config"))


# ========== 成本分析 ==========

@app.route("/analysis/cost")
@login_required
def analysis_cost():
    return render_template("analysis/cost.html")


@app.route("/analysis/cost/data")
@login_required
def analysis_cost_data():
    days = request.args.get("days", 90, type=int)
    start_date = date.today() - timedelta(days=days)
    records = EnergyConsumption.query.filter(
        EnergyConsumption.record_date >= start_date
    ).order_by(EnergyConsumption.record_date.asc()).all()
    return jsonify({
        "labels": [r.record_date.strftime("%m-%d") for r in records],
        "total_power": [r.total_power for r in records],
        "unit_power": [r.unit_power for r in records],
        "chemical_cost": [r.chemical_cost for r in records],
        "total_cost": [r.total_cost for r in records],
        "daily_output": [r.daily_output for r in records],
    })


# ========== 设备状态快捷操作 ==========

@app.route("/devices/status/<int:device_id>", methods=["POST"])
@login_required
def device_change_status(device_id):
    device = db.session.get(Device, device_id)
    if not device:
        abort(404)
    new_status = request.form.get("status", "running")
    if new_status in ["running", "stopped", "fault", "maintenance"]:
        device.status = new_status
        db.session.commit()
        flash(f"设备 {device.device_name} 状态已变更为: {new_status}", "success")
    return redirect(request.referrer or url_for("device_list"))


# ========== 数据导出 ==========

@app.route("/export/water-quality")
@login_required
def export_water_quality():
    """导出水质监测数据为 Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from io import BytesIO

    point = request.args.get("point", "")
    query = WaterQualityRecord.query
    if point:
        query = query.filter(WaterQualityRecord.point_name == point)
    records = query.order_by(WaterQualityRecord.monitor_time.desc()).limit(5000).all()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "水质监测数据"

    headers = ["ID", "监测点位", "pH值", "浊度(NTU)", "余氯(mg/L)",
               "COD(mg/L)", "氨氮(mg/L)", "菌落总数(CFU/mL)", "监测时间", "录入人"]
    header_fill = PatternFill(start_color="2B579A", end_color="2B579A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row_idx, r in enumerate(records, 2):
        ws.cell(row=row_idx, column=1, value=r.id)
        ws.cell(row=row_idx, column=2, value=r.point_name)
        ws.cell(row=row_idx, column=3, value=r.ph_value)
        ws.cell(row=row_idx, column=4, value=r.turbidity)
        ws.cell(row=row_idx, column=5, value=r.residual_chlorine)
        ws.cell(row=row_idx, column=6, value=r.cod)
        ws.cell(row=row_idx, column=7, value=r.ammonia_nitrogen)
        ws.cell(row=row_idx, column=8, value=r.total_bacteria)
        ws.cell(row=row_idx, column=9, value=r.monitor_time.strftime("%Y-%m-%d %H:%M") if r.monitor_time else "")
        ws.cell(row=row_idx, column=10, value=r.create_by or "")

    for col in range(1, len(headers) + 1):
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = 18

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"水质监测数据_{date.today().strftime('%Y%m%d')}.xlsx",
    )


@app.route("/export/production")
@login_required
def export_production():
    """导出生产运行记录为 Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from io import BytesIO

    records = ProductionRecord.query.order_by(ProductionRecord.record_date.desc()).limit(5000).all()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "生产运行记录"

    headers = ["ID", "日期", "班次", "班组", "进水量", "出水量",
               "PAC投加", "PAM投加", "加氯量", "电耗(kWh)", "操作人", "备注"]
    header_fill = PatternFill(start_color="2B579A", end_color="2B579A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row_idx, r in enumerate(records, 2):
        ws.cell(row=row_idx, column=1, value=r.id)
        ws.cell(row=row_idx, column=2, value=r.record_date.strftime("%Y-%m-%d") if r.record_date else "")
        ws.cell(row=row_idx, column=3, value=r.shift or "")
        ws.cell(row=row_idx, column=4, value=r.team or "")
        ws.cell(row=row_idx, column=5, value=r.inlet_flow)
        ws.cell(row=row_idx, column=6, value=r.outlet_flow)
        ws.cell(row=row_idx, column=7, value=r.pac_dosage)
        ws.cell(row=row_idx, column=8, value=r.pam_dosage)
        ws.cell(row=row_idx, column=9, value=r.chlorine_dosage)
        ws.cell(row=row_idx, column=10, value=r.power_consumption)
        ws.cell(row=row_idx, column=11, value=r.operator or "")
        ws.cell(row=row_idx, column=12, value=r.remark or "")

    for col in range(1, len(headers) + 1):
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = 16

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"生产运行记录_{date.today().strftime('%Y%m%d')}.xlsx",
    )


@app.route("/export/water-usage")
@login_required
def export_water_usage():
    """导出区域用水数据为 Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from io import BytesIO

    hours = request.args.get("hours", 168, type=int)
    start_time = datetime.now() - timedelta(hours=hours)
    records = AreaWaterUsage.query.filter(
        AreaWaterUsage.record_time >= start_time
    ).order_by(AreaWaterUsage.record_time.asc()).all()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "区域用水数据"

    headers = ["ID", "区域", "用水量(m³)", "瞬时流量(m³/h)", "水压(MPa)", "记录时间"]
    header_fill = PatternFill(start_color="2B579A", end_color="2B579A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")

    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row_idx, r in enumerate(records, 2):
        ws.cell(row=row_idx, column=1, value=r.id)
        ws.cell(row=row_idx, column=2, value=r.area_name)
        ws.cell(row=row_idx, column=3, value=r.usage_amount)
        ws.cell(row=row_idx, column=4, value=r.flow_rate)
        ws.cell(row=row_idx, column=5, value=r.pressure)
        ws.cell(row=row_idx, column=6, value=r.record_time.strftime("%Y-%m-%d %H:%M") if r.record_time else "")

    for col in range(1, len(headers) + 1):
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = 18

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"区域用水数据_{date.today().strftime('%Y%m%d')}.xlsx",
    )


# ========== 仪表盘实时数据 API ==========

@app.route("/dashboard/realtime")
@login_required
def dashboard_realtime():
    """仪表盘实时数据刷新 API"""
    today = date.today()
    month_start = today.replace(day=1)

    # 当日产水量
    today_prod = ProductionRecord.query.filter(
        ProductionRecord.record_date == today
    ).first()
    daily_output = today_prod.outlet_flow if today_prod else 0

    # 当月累计产量
    month_prod = ProductionRecord.query.filter(
        ProductionRecord.record_date >= month_start
    ).with_entities(func.sum(ProductionRecord.outlet_flow)).scalar() or 0

    # 今日能耗
    today_energy = EnergyConsumption.query.filter(
        EnergyConsumption.record_date == today
    ).first()
    today_power = today_energy.total_power if today_energy else 0

    # 待处理报警
    pending_count = AlarmRecord.query.filter_by(status="pending").count()

    # 各区域当前用水
    areas_usage = []
    distinct_areas = db.session.query(AreaWaterUsage.area_name).distinct().all()
    for (area_name,) in distinct_areas:
        latest = AreaWaterUsage.query.filter_by(area_name=area_name).order_by(
            AreaWaterUsage.record_time.desc()).first()
        if latest:
            areas_usage.append({
                "area_name": latest.area_name,
                "usage_amount": latest.usage_amount,
                "flow_rate": latest.flow_rate,
            })

    # 出厂水水质
    latest_quality = WaterQualityRecord.query.filter_by(point_name="出厂水").order_by(
        WaterQualityRecord.monitor_time.desc()).first()

    return jsonify({
        "daily_output": round(daily_output, 0),
        "month_output": round(month_prod, 0),
        "today_power": round(today_power, 0),
        "pending_alarms": pending_count,
        "areas_usage": areas_usage,
        "latest_quality": {
            "ph_value": latest_quality.ph_value if latest_quality else None,
            "turbidity": latest_quality.turbidity if latest_quality else None,
            "residual_chlorine": latest_quality.residual_chlorine if latest_quality else None,
        } if latest_quality else None,
        "update_time": datetime.now().strftime("%H:%M:%S"),
    })


# ========== 模拟数据生成器（应用内置） ==========

def init_mock_data():
    """应用启动时自动检查并生成模拟数据"""
    import random
    from datetime import datetime as dt_mod, timedelta as td_mod

    # 如果已有用户数据则跳过
    if User.query.count() > 0:
        return

    print("[Init] 检测到数据库为空，正在生成模拟数据...")

    # 1. 用户
    users_data = [
        ("admin", "admin123", "张主任", "admin"),
        ("zhangwei", "pass123", "张伟", "user"),
        ("lina", "pass123", "李娜", "user"),
        ("wanglei", "pass123", "王磊", "user"),
        ("chenjing", "pass123", "陈静", "user"),
    ]
    for u in users_data:
        user = User(username=u[0], real_name=u[2], role=u[3], phone="1380000" + str(random.randint(1000,9999)), is_active=True)
        user.set_password(u[1])
        db.session.add(user)
    db.session.commit()

    # 2. 设备分类
    cats = ["水泵", "风机", "阀门", "加药设备", "仪表", "电气设备"]
    for c in cats:
        db.session.add(DeviceCategory(name=c, code=c.upper()[:5]))
    db.session.commit()

    # 3. 设备
    devices_data = [
        ("PUMP-001", "1# 进水泵", 1, "进水泵房", "running"),
        ("PUMP-002", "2# 进水泵", 1, "进水泵房", "running"),
        ("PUMP-005", "出厂加压泵", 1, "送水泵房", "running"),
        ("FAN-001", "1# 曝气风机", 2, "生化池", "running"),
        ("FAN-002", "2# 曝气风机", 2, "生化池", "fault"),
        ("VALVE-001", "进水电动阀", 3, "进水口", "running"),
        ("VALVE-002", "出水调节阀", 3, "出水口", "running"),
        ("DOSING-001", "PAC 加药泵", 4, "加药间", "running"),
        ("METER-001", "进水流量计", 5, "进水管道", "running"),
        ("METER-002", "出水浊度仪", 5, "出水口", "running"),
        ("ELECTRIC-001", "1#变频器", 6, "配电室", "running"),
        ("ELECTRIC-002", "PLC 控制柜", 6, "中控室", "running"),
    ]
    for d in devices_data:
        db.session.add(Device(device_code=d[0], device_name=d[1], category_id=d[2], location=d[3], status=d[4],
                              model="标准型", manufacturer="国产"))
    db.session.commit()

    # 4. 水质标准
    standards = [
        ("ph_value", "pH 值", 6.5, 8.5),
        ("turbidity", "浊度", 0, 1.0),
        ("residual_chlorine", "余氯", 0.3, 4.0),
        ("cod", "COD", 0, 15),
        ("ammonia_nitrogen", "氨氮", 0, 0.5),
        ("total_bacteria", "菌落总数", 0, 100),
    ]
    for s in standards:
        db.session.add(WaterQualityStandard(indicator=s[0], indicator_name=s[1], min_value=s[2], max_value=s[3],
                                             unit="mg/L", standard="GB 5749-2022"))
    db.session.commit()

    # 5. 水质记录（近60天，每天2条）
    points = ["进水口", "沉淀池出水", "滤池出水", "出厂水"]
    base = dt_mod.now() - td_mod(days=60)
    for i in range(480):
        t = base + td_mod(hours=i * 3)
        point = points[i % 4]
        wq = WaterQualityRecord(
            point_name=point, monitor_time=t,
            ph_value=round(random.uniform(6.8, 7.8), 2),
            turbidity=round(random.uniform(0.1, 0.8), 3) if point != "进水口" else round(random.uniform(5, 30), 2),
            residual_chlorine=round(random.uniform(0.3, 2.0), 3) if point == "出厂水" else round(random.uniform(0.05, 0.2), 3),
            cod=round(random.uniform(3, 12), 1) if point != "进水口" else round(random.uniform(15, 50), 1),
            ammonia_nitrogen=round(random.uniform(0.05, 0.4), 3) if point != "进水口" else round(random.uniform(1.0, 4.0), 3),
            total_bacteria=random.randint(5, 80) if point == "出厂水" else random.randint(100, 800),
            create_by="系统",
        )
        db.session.add(wq)
        if i % 50 == 0:
            db.session.flush()
    db.session.commit()

    # 6. 生产记录（近90天，每天3条）
    base = dt_mod.now() - td_mod(days=90)
    shifts = ["早班", "中班", "夜班"]
    teams = ["甲班", "乙班", "丙班"]
    for day in range(90):
        d = (base + td_mod(days=day)).date()
        for shift_idx in range(3):
            pr = ProductionRecord(
                record_date=d, shift=shifts[shift_idx], team=teams[day % 3],
                inlet_flow=round(random.uniform(3500, 4800), 1),
                outlet_flow=round(random.uniform(3400, 4700), 1),
                pac_dosage=round(random.uniform(120, 200), 1),
                pam_dosage=round(random.uniform(5, 15), 1),
                chlorine_dosage=round(random.uniform(30, 60), 1),
                power_consumption=round(random.uniform(1200, 1800), 1),
                operator="系统",
            )
            db.session.add(pr)
    db.session.commit()

    # 7. 能耗记录（近90天，每天1条）
    base = dt_mod.now() - td_mod(days=90)
    for day in range(90):
        d = (base + td_mod(days=day)).date()
        output = random.uniform(10000, 14500)
        ec = EnergyConsumption(
            record_date=d,
            total_power=round(random.uniform(3800, 5200), 1),
            unit_power=round(random.uniform(0.28, 0.42), 4),
            chemical_cost=round(random.uniform(0.05, 0.12), 4),
            total_cost=round(random.uniform(0.35, 0.55), 4),
            daily_output=round(output, 1),
        )
        db.session.add(ec)
    db.session.commit()

    # 7.5 排班表（当前月）
    today_d = dt_mod.now()
    teams_for_shift = ["甲班", "乙班", "丙班"]
    leaders_for_shift = ["张三", "李四", "王五", "赵六", "钱七"]
    shift_names = ["早班", "中班", "夜班"]
    month_start = today_d.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_month = (month_start.replace(day=28) + td_mod(days=4)).replace(day=1)
    day_count = (next_month - month_start).days
    for day_offset in range(day_count):
        d = (month_start + td_mod(days=day_offset)).date()
        weekday = d.weekday()
        # 每天生成2~3个班次
        num_shifts = 3 if weekday < 5 else 2  # 周末少一个班
        used_teams = random.sample(teams_for_shift, num_shifts)
        for i in range(num_shifts):
            db.session.add(ShiftSchedule(
                schedule_date=d,
                shift=shift_names[i],
                team_name=used_teams[i],
                leader=random.choice(leaders_for_shift),
                members=",".join(random.sample(["工人A", "工人B", "工人C", "工人D", "工人E"], random.randint(2, 4))),
                remark="" if random.random() > 0.3 else random.choice(["正常运转", "设备轮换", "高峰供水", "节能模式"]),
            ))
    db.session.commit()

    # 8. 区域用水（近7天，每30分钟一条）
    areas_config = [
        ("A区（东区居民区）", 3500, 150, 0.35),
        ("B区（西区居民区）", 2800, 120, 0.32),
        ("C区（工业区）", 4200, 180, 0.40),
        ("D区（商业区）", 1800, 80, 0.28),
        ("全厂总出水", 12300, 520, 0.45),
    ]
    base = dt_mod.now() - td_mod(days=7)
    sid = 0
    for hour_offset in range(0, 7 * 24 * 2):  # 7天，每30分钟
        t = base + td_mod(minutes=hour_offset * 30)
        hour = t.hour
        if 6 <= hour < 9:
            peak = random.uniform(1.2, 1.5)
        elif 17 <= hour < 22:
            peak = random.uniform(1.3, 1.6)
        elif 23 <= hour or hour < 5:
            peak = random.uniform(0.3, 0.6)
        else:
            peak = random.uniform(0.8, 1.1)

        for area_name, base_usage, base_flow, base_pressure in areas_config:
            if "工业区" in area_name and (hour < 6 or hour >= 23):
                factor = random.uniform(0.7, 0.85)
            else:
                factor = peak

            sid += 1
            usage = round(base_usage / 48 * factor, 2)
            flow = round(base_flow * factor, 2)
            pressure = round(base_pressure * (0.9 + factor * 0.1), 3)
            db.session.add(AreaWaterUsage(
                area_name=area_name, usage_amount=usage, flow_rate=flow,
                pressure=pressure, record_time=t,
            ))

    db.session.commit()

    # 9. 报警规则
    rules = [
        ("进水 pH 异常", "water_quality", "重要"),
        ("出厂水浊度超标", "water_quality", "紧急"),
        ("设备故障报警", "device", "紧急"),
        ("产水量异常", "production", "一般"),
    ]
    for r in rules:
        db.session.add(AlarmRule(rule_name=r[0], alarm_type=r[1], alarm_level=r[2],
                                  condition_desc=r[0], is_active=True))
    db.session.commit()

    # 10. 报警记录
    for i in range(20):
        t = dt_mod.now() - td_mod(hours=random.randint(1, 168))
        alarm_type = random.choice(["water_quality", "device", "production"])
        level = random.choice(["紧急", "重要", "一般"])
        status = random.choice(["pending", "confirmed", "resolved"])
        ar = AlarmRecord(
            alarm_type=alarm_type, alarm_level=level,
            source="系统", description=f"模拟报警#{i+1}: {alarm_type}异常",
            status=status, created_at=t,
        )
        db.session.add(ar)
    db.session.commit()

    # 11. 系统配置
    defaults = [
        ("plant_name", "城东水厂", "水厂名称"),
        ("plant_capacity", "100000", "设计日处理能力(吨)"),
        ("refresh_interval", "10", "刷新间隔(秒)"),
        ("energy_unit_price", "0.85", "电价(元/度)"),
    ]
    for k, v, desc in defaults:
        db.session.add(SystemConfig(config_key=k, config_value=v, description=desc))
    db.session.commit()

    print(f"[Init] 模拟数据生成完成！共生成 {User.query.count()} 用户, {Device.query.count()} 设备, "
          f"{WaterQualityRecord.query.count()} 水质记录, {ProductionRecord.query.count()} 生产记录, "
          f"{AreaWaterUsage.query.count()} 区域用水记录")


@app.route("/init-data")
def init_data_route():
    """一键初始化/重置模拟数据"""
    # 清空所有数据
    for model in [AreaWaterUsage, AlarmRecord, AlarmRule, ShiftSchedule,
                  EnergyConsumption, ProductionRecord, DeviceMaintenance,
                  Device, DeviceCategory, WaterQualityRecord,
                  WaterQualityStandard, SystemConfig, User]:
        try:
            model.query.delete()
        except:
            pass
    db.session.commit()
    init_mock_data()
    return "<h2>✓ 模拟数据已生成！</h2><p>共 {} 条记录</p><a href='/dashboard'>返回仪表盘</a>".format(
        User.query.count() + Device.query.count() + WaterQualityRecord.query.count()
    )


# ========== 主入口 ==========

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        init_mock_data()
    app.run(debug=True, host="0.0.0.0", port=5000)
