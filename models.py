"""数据库模型"""
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


# ========== 用户与权限 ==========

class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    real_name = db.Column(db.String(50), nullable=False)
    phone = db.Column(db.String(20), default="")
    role = db.Column(db.String(20), default="user")  # admin / user
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=db.func.now())

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<User {self.username}>"


# ========== 水质监测 ==========

class WaterQualityRecord(db.Model):
    __tablename__ = "water_quality_records"

    id = db.Column(db.Integer, primary_key=True)
    point_name = db.Column(db.String(50), nullable=False)
    ph_value = db.Column(db.Float)
    turbidity = db.Column(db.Float)
    residual_chlorine = db.Column(db.Float)
    cod = db.Column(db.Float)
    ammonia_nitrogen = db.Column(db.Float)
    total_bacteria = db.Column(db.Integer)
    monitor_time = db.Column(db.DateTime, nullable=False)
    create_by = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=db.func.now())


class WaterQualityStandard(db.Model):
    __tablename__ = "water_quality_standards"

    id = db.Column(db.Integer, primary_key=True)
    indicator = db.Column(db.String(50), nullable=False, unique=True)
    indicator_name = db.Column(db.String(100))
    unit = db.Column(db.String(20))
    min_value = db.Column(db.Float)
    max_value = db.Column(db.Float)
    standard = db.Column(db.String(100))


# ========== 设备管理 ==========

class DeviceCategory(db.Model):
    __tablename__ = "device_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    code = db.Column(db.String(50))
    description = db.Column(db.String(200))


class Device(db.Model):
    __tablename__ = "devices"

    id = db.Column(db.Integer, primary_key=True)
    device_code = db.Column(db.String(50), unique=True, nullable=False)
    device_name = db.Column(db.String(100), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("device_categories.id"))
    model = db.Column(db.String(100))
    location = db.Column(db.String(100))
    status = db.Column(db.String(20), default="running")  # running/stopped/fault/maintenance
    install_date = db.Column(db.Date)
    manufacturer = db.Column(db.String(100))
    remark = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=db.func.now())

    category = db.relationship("DeviceCategory", backref="devices", lazy=True)


class DeviceMaintenance(db.Model):
    __tablename__ = "device_maintenance"

    id = db.Column(db.Integer, primary_key=True)
    device_code = db.Column(db.String(50), db.ForeignKey("devices.device_code"))
    device_name = db.Column(db.String(100))
    maintenance_type = db.Column(db.String(50))
    description = db.Column(db.Text)
    maintenance_person = db.Column(db.String(50))
    maintenance_date = db.Column(db.Date)
    cost = db.Column(db.Float, default=0)
    remark = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=db.func.now())

    device = db.relationship("Device", backref="maintenance_records", lazy=True)


# ========== 生产运行 ==========

class ProductionRecord(db.Model):
    __tablename__ = "production_records"

    id = db.Column(db.Integer, primary_key=True)
    record_date = db.Column(db.Date, nullable=False)
    shift = db.Column(db.String(30))
    team = db.Column(db.String(20))
    inlet_flow = db.Column(db.Float)
    outlet_flow = db.Column(db.Float)
    pac_dosage = db.Column(db.Float)
    pam_dosage = db.Column(db.Float)
    chlorine_dosage = db.Column(db.Float)
    power_consumption = db.Column(db.Float)
    operator = db.Column(db.String(50))
    remark = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=db.func.now())


class EnergyConsumption(db.Model):
    __tablename__ = "energy_consumption"

    id = db.Column(db.Integer, primary_key=True)
    record_date = db.Column(db.Date, nullable=False)
    total_power = db.Column(db.Float)
    unit_power = db.Column(db.Float)
    chemical_cost = db.Column(db.Float)
    total_cost = db.Column(db.Float)
    daily_output = db.Column(db.Float)
    remark = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=db.func.now())


class ShiftSchedule(db.Model):
    __tablename__ = "shift_schedule"

    id = db.Column(db.Integer, primary_key=True)
    schedule_date = db.Column(db.Date, nullable=False)
    shift = db.Column(db.String(20))
    team_name = db.Column(db.String(20))
    leader = db.Column(db.String(50))
    members = db.Column(db.String(200))
    remark = db.Column(db.Text, default="")


# ========== 报警管理 ==========

class AlarmRule(db.Model):
    __tablename__ = "alarm_rules"

    id = db.Column(db.Integer, primary_key=True)
    rule_name = db.Column(db.String(100), nullable=False)
    alarm_type = db.Column(db.String(50))  # water_quality / device / production
    alarm_level = db.Column(db.String(20))  # 紧急 / 重要 / 一般
    condition_desc = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=db.func.now())


class AlarmRecord(db.Model):
    __tablename__ = "alarm_records"

    id = db.Column(db.Integer, primary_key=True)
    alarm_type = db.Column(db.String(50))
    alarm_level = db.Column(db.String(20))
    source = db.Column(db.String(100))
    description = db.Column(db.Text)
    status = db.Column(db.String(20), default="pending")  # pending/confirmed/resolved
    confirmed_by = db.Column(db.String(50))
    confirmed_at = db.Column(db.DateTime)
    handling_note = db.Column(db.Text)
    resolved_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=db.func.now())


# ========== 系统管理 ==========

class OperationLog(db.Model):
    __tablename__ = "operation_logs"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50))
    real_name = db.Column(db.String(50))
    action = db.Column(db.String(100))
    detail = db.Column(db.Text)
    ip_address = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=db.func.now())


class SystemConfig(db.Model):
    __tablename__ = "system_config"

    id = db.Column(db.Integer, primary_key=True)
    config_key = db.Column(db.String(100), unique=True, nullable=False)
    config_value = db.Column(db.String(200))
    description = db.Column(db.String(200))


class AreaWaterUsage(db.Model):
    """区域用水量实时监测"""
    __tablename__ = "area_water_usage"

    id = db.Column(db.Integer, primary_key=True)
    area_name = db.Column(db.String(50), nullable=False)      # 区域名称
    usage_amount = db.Column(db.Float)                          # 累计用水量 (m³)
    flow_rate = db.Column(db.Float)                             # 瞬时流量 (m³/h)
    pressure = db.Column(db.Float)                              # 水压 (MPa)
    record_time = db.Column(db.DateTime, nullable=False)        # 记录时间
    created_at = db.Column(db.DateTime, default=db.func.now())
