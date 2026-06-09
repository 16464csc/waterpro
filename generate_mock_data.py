"""
水厂智慧管理平台 - 模拟数据生成器
生成所有核心表的模拟数据，输出到 Excel 文件
"""

import random
import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

# ========== 固定配置数据 ==========

# 设备分类
DEVICE_CATEGORIES = [
    {"id": 1, "name": "水泵", "code": "PUMP", "description": "各类离心泵、潜水泵等"},
    {"id": 2, "name": "风机", "code": "FAN", "description": "鼓风机、曝气风机等"},
    {"id": 3, "name": "阀门", "code": "VALVE", "description": "电动阀、气动阀、闸阀等"},
    {"id": 4, "name": "加药设备", "code": "DOSING", "description": "加药泵、搅拌机等"},
    {"id": 5, "name": "仪表", "code": "METER", "description": "流量计、压力表、水质分析仪等"},
    {"id": 6, "name": "电气设备", "code": "ELECTRIC", "description": "配电柜、变频器、PLC等"},
]

# 用户数据
USERS = [
    {"username": "admin", "password": "admin123", "real_name": "张主任", "phone": "13800001111", "role": "admin", "is_active": 1},
    {"username": "zhangwei", "password": "pass123", "real_name": "张伟", "phone": "13800001122", "role": "user", "is_active": 1},
    {"username": "lina", "password": "pass123", "real_name": "李娜", "phone": "13800001133", "role": "user", "is_active": 1},
    {"username": "wanglei", "password": "pass123", "real_name": "王磊", "phone": "13800001144", "role": "user", "is_active": 1},
    {"username": "chenjing", "password": "pass123", "real_name": "陈静", "phone": "13800001155", "role": "user", "is_active": 1},
    {"username": "liuyang", "password": "pass123", "real_name": "刘洋", "phone": "13800001166", "role": "user", "is_active": 1},
    {"username": "sunpeng", "password": "pass123", "real_name": "孙鹏", "phone": "13800001177", "role": "user", "is_active": 0},
    {"username": "zhoujie", "password": "pass123", "real_name": "周洁", "phone": "13800001188", "role": "user", "is_active": 1},
]

# 设备台账（15台设备）
DEVICES = [
    {"device_code": "PUMP-001", "device_name": "1# 进水泵", "category_id": 1, "model": "KQSN350-N9/487", "location": "进水泵房", "status": "running", "install_date": "2021-03-15", "manufacturer": "凯泉泵业", "remark": "变频控制"},
    {"device_code": "PUMP-002", "device_name": "2# 进水泵", "category_id": 1, "model": "KQSN350-N9/487", "location": "进水泵房", "status": "running", "install_date": "2021-03-15", "manufacturer": "凯泉泵业", "remark": "变频控制"},
    {"device_code": "PUMP-003", "device_name": "1# 反冲洗泵", "category_id": 1, "model": "IS200-150-400", "location": "滤池车间", "status": "stopped", "install_date": "2020-06-20", "manufacturer": "南方泵业", "remark": ""},
    {"device_code": "PUMP-004", "device_name": "2# 反冲洗泵", "category_id": 1, "model": "IS200-150-400", "location": "滤池车间", "status": "maintenance", "install_date": "2020-06-20", "manufacturer": "南方泵业", "remark": "正在进行年度大修"},
    {"device_code": "PUMP-005", "device_name": "出厂加压泵", "category_id": 1, "model": "DFSS350-6N/4", "location": "送水泵房", "status": "running", "install_date": "2022-01-10", "manufacturer": "东方泵业", "remark": ""},
    {"device_code": "FAN-001", "device_name": "1# 曝气风机", "category_id": 2, "model": "BK6003", "location": "生化池", "status": "running", "install_date": "2021-07-01", "manufacturer": "罗斯特", "remark": ""},
    {"device_code": "FAN-002", "device_name": "2# 曝气风机", "category_id": 2, "model": "BK6003", "location": "生化池", "status": "fault", "install_date": "2021-07-01", "manufacturer": "罗斯特", "remark": "轴承异响，待维修"},
    {"device_code": "VALVE-001", "device_name": "进水电动阀", "category_id": 3, "model": "D941X-10 DN400", "location": "进水口", "status": "running", "install_date": "2020-05-10", "manufacturer": "良工阀门", "remark": ""},
    {"device_code": "VALVE-002", "device_name": "出水调节阀", "category_id": 3, "model": "Z941H-16 DN300", "location": "出水口", "status": "running", "install_date": "2020-05-10", "manufacturer": "良工阀门", "remark": ""},
    {"device_code": "DOSING-001", "device_name": "PAC 加药泵", "category_id": 4, "model": "GM0050", "location": "加药间", "status": "running", "install_date": "2022-03-20", "manufacturer": "米顿罗", "remark": ""},
    {"device_code": "DOSING-002", "device_name": "PAM 加药泵", "category_id": 4, "model": "GM0025", "location": "加药间", "status": "stopped", "install_date": "2022-03-20", "manufacturer": "米顿罗", "remark": "备用泵"},
    {"device_code": "METER-001", "device_name": "进水流量计", "category_id": 5, "model": "OPTIFLUX 2300", "location": "进水管道", "status": "running", "install_date": "2020-04-01", "manufacturer": "Krohne", "remark": "电磁流量计"},
    {"device_code": "METER-002", "device_name": "出水浊度仪", "category_id": 5, "model": "1720E", "location": "出水口", "status": "running", "install_date": "2021-09-15", "manufacturer": "哈希", "remark": ""},
    {"device_code": "ELECTRIC-001", "device_name": "1# 进水泵变频器", "category_id": 6, "model": "ACS880-01-246A-3", "location": "配电室", "status": "running", "install_date": "2021-03-15", "manufacturer": "ABB", "remark": ""},
    {"device_code": "ELECTRIC-002", "device_name": "PLC 控制柜", "category_id": 6, "model": "S7-1500", "location": "中控室", "status": "running", "install_date": "2020-04-01", "manufacturer": "西门子", "remark": "主站控制系统"},
]

# 水质标准配置
WATER_QUALITY_STANDARDS = [
    {"indicator": "ph_value", "indicator_name": "pH 值", "unit": "-", "min_value": 6.5, "max_value": 8.5, "standard": "GB 5749-2022"},
    {"indicator": "turbidity", "indicator_name": "浊度", "unit": "NTU", "min_value": 0, "max_value": 1.0, "standard": "GB 5749-2022"},
    {"indicator": "residual_chlorine", "indicator_name": "余氯", "unit": "mg/L", "min_value": 0.3, "max_value": 4.0, "standard": "GB 5749-2022"},
    {"indicator": "cod", "indicator_name": "化学需氧量(COD)", "unit": "mg/L", "min_value": 0, "max_value": 15, "standard": "GB 5749-2022"},
    {"indicator": "ammonia_nitrogen", "indicator_name": "氨氮", "unit": "mg/L", "min_value": 0, "max_value": 0.5, "standard": "GB 5749-2022"},
    {"indicator": "total_bacteria", "indicator_name": "菌落总数", "unit": "CFU/mL", "min_value": 0, "max_value": 100, "standard": "GB 5749-2022"},
]

# 监测点位
MONITOR_POINTS = ["进水口", "沉淀池出水", "滤池出水", "出厂水"]

# 区域用水监测配置
AREA_WATER_USAGE_CONFIG = [
    {"area_name": "A区（东区居民区）", "base_usage": 3500, "base_flow": 150, "base_pressure": 0.35},
    {"area_name": "B区（西区居民区）", "base_usage": 2800, "base_flow": 120, "base_pressure": 0.32},
    {"area_name": "C区（工业区）", "base_usage": 4200, "base_flow": 180, "base_pressure": 0.40},
    {"area_name": "D区（商业区）", "base_usage": 1800, "base_flow": 80, "base_pressure": 0.28},
    {"area_name": "全厂总出水", "base_usage": 12300, "base_flow": 520, "base_pressure": 0.45},
]

# 报警规则
ALARM_RULES = [
    {"rule_name": "进水 pH 异常", "alarm_type": "water_quality", "alarm_level": "重要", "condition_desc": "pH < 6.0 或 pH > 9.0", "is_active": 1},
    {"rule_name": "出厂水浊度超标", "alarm_type": "water_quality", "alarm_level": "紧急", "condition_desc": "浊度 > 1.0 NTU", "is_active": 1},
    {"rule_name": "出厂水余氯异常", "alarm_type": "water_quality", "alarm_level": "重要", "condition_desc": "余氯 < 0.3 mg/L 或 > 4.0 mg/L", "is_active": 1},
    {"rule_name": "COD 超标", "alarm_type": "water_quality", "alarm_level": "重要", "condition_desc": "COD > 15 mg/L", "is_active": 1},
    {"rule_name": "氨氮超标", "alarm_type": "water_quality", "alarm_level": "紧急", "condition_desc": "氨氮 > 0.5 mg/L", "is_active": 1},
    {"rule_name": "设备故障报警", "alarm_type": "device", "alarm_level": "紧急", "condition_desc": "设备状态变为 fault", "is_active": 1},
    {"rule_name": "设备离线报警", "alarm_type": "device", "alarm_level": "重要", "condition_desc": "设备心跳超时 5 分钟", "is_active": 0},
    {"rule_name": "产水量异常", "alarm_type": "production", "alarm_level": "一般", "condition_desc": "瞬时流量低于设计值 30%", "is_active": 1},
]

# 系统配置
SYSTEM_CONFIG = [
    {"config_key": "refresh_interval", "config_value": "10", "description": "数据刷新间隔（秒）"},
    {"config_key": "alarm_notify_interval", "config_value": "300", "description": "报警通知最小间隔（秒）"},
    {"config_key": "data_retention_days", "config_value": "365", "description": "数据保留天数"},
    {"config_key": "plant_name", "config_value": "城东水厂", "description": "水厂名称"},
    {"config_key": "plant_capacity", "config_value": "100000", "description": "设计日处理能力（吨/日）"},
    {"config_key": "shift_count", "config_value": "3", "description": "每日班次数"},
    {"config_key": "energy_unit_price", "config_value": "0.85", "description": "电价（元/度）"},
]

# 生成历史日期的辅助函数
def random_date(start_year=2025, end_year=None):
    """生成范围内的随机日期"""
    start = datetime.date(start_year, 1, 1)
    end = datetime.date.today() if end_year is None else datetime.date(end_year, 6, 9)
    delta = end - start
    random_days = random.randint(0, delta.days)
    return start + datetime.timedelta(days=random_days)

def random_datetime(start_year=2025, end_year=None):
    """生成范围内的随机日期时间"""
    d = random_date(start_year, end_year)
    t = datetime.time(random.randint(0, 23), random.randint(0, 59), random.randint(0, 59))
    return datetime.datetime.combine(d, t)

def random_normal(mu, sigma, decimal=2):
    """生成符合正态分布的值，保留指定小数位"""
    val = random.gauss(mu, sigma)
    return round(val, decimal)

def clamp(value, min_val, max_val):
    """将值限制在范围内"""
    return max(min_val, min(max_val, value))

# ========== 数据生成 ==========

def generate_water_quality_records(count=150):
    """生成水质监测记录"""
    records = []
    for i in range(count):
        dt = random_datetime(2025, 2026)
        point = random.choice(MONITOR_POINTS)
        records.append({
            "id": i + 1,
            "point_name": point,
            "ph_value": random_normal(7.2, 0.5, 2),
            "turbidity": random_normal(0.5, 0.3, 3) if point != "进水口" else random_normal(15, 8, 3),
            "residual_chlorine": random_normal(1.2, 0.4, 3) if point == "出厂水" else random_normal(0.1, 0.1, 3),
            "cod": random_normal(8, 3, 2) if point != "进水口" else random_normal(35, 12, 2),
            "ammonia_nitrogen": random_normal(0.2, 0.12, 3) if point != "进水口" else random_normal(2.5, 1.0, 3),
            "total_bacteria": int(random_normal(20, 15)) if point == "出厂水" else int(random_normal(500, 300)),
            "monitor_time": dt.strftime("%Y-%m-%d %H:%M:%S"),
            "create_by": random.choice([u["real_name"] for u in USERS]),
            "created_at": dt.strftime("%Y-%m-%d %H:%M:%S"),
        })
    # 按时间排序
    records.sort(key=lambda r: r["monitor_time"])
    for i, r in enumerate(records):
        r["id"] = i + 1
    return records

def generate_device_maintenance(count=25):
    """生成设备维护记录"""
    records = []
    maintenance_types = ["日常保养", "小修", "中修", "大修", "故障维修", "定期校准"]
    for i in range(count):
        device = random.choice(DEVICES)
        dt = random_datetime(2024, 2026)
        maint_type = random.choice(maintenance_types)
        records.append({
            "id": i + 1,
            "device_code": device["device_code"],
            "device_name": device["device_name"],
            "maintenance_type": maint_type,
            "description": f"{device['device_name']}{maint_type}",
            "maintenance_person": random.choice([u["real_name"] for u in USERS]),
            "maintenance_date": dt.strftime("%Y-%m-%d"),
            "cost": round(random.uniform(200, 8000), 2) if maint_type in ["中修", "大修"] else round(random.uniform(50, 1500), 2),
            "remark": "正常完成" if random.random() > 0.2 else "需返厂处理" if random.random() > 0.5 else "待观察",
            "created_at": dt.strftime("%Y-%m-%d %H:%M:%S"),
        })
    records.sort(key=lambda r: r["maintenance_date"])
    for i, r in enumerate(records):
        r["id"] = i + 1
    return records

def generate_production_records(count=300):
    """生成生产运行记录"""
    records = []
    shifts = ["早班(08:00-16:00)", "中班(16:00-00:00)", "夜班(00:00-08:00)"]
    teams = ["甲班", "乙班", "丙班"]
    for i in range(count):
        dt = random_date(2025, 2026)
        records.append({
            "id": i + 1,
            "record_date": dt.strftime("%Y-%m-%d"),
            "shift": random.choice(shifts),
            "team": random.choice(teams),
            "inlet_flow": round(random.uniform(3500, 4800), 2),
            "outlet_flow": round(random.uniform(3400, 4700), 2),
            "pac_dosage": round(random.uniform(120, 200), 2),
            "pam_dosage": round(random.uniform(5, 15), 2),
            "chlorine_dosage": round(random.uniform(30, 60), 2),
            "power_consumption": round(random.uniform(1200, 1800), 2),
            "operator": random.choice([u["real_name"] for u in USERS]),
            "remark": random.choice(["", "正常运行", "夜间低压运行", "高峰供水", "设备轮换"]),
            "created_at": datetime.datetime.combine(dt, datetime.time(23, 0)).strftime("%Y-%m-%d %H:%M:%S"),
        })
    records.sort(key=lambda r: r["record_date"])
    for i, r in enumerate(records):
        r["id"] = i + 1
    return records

def generate_energy_consumption(count=60):
    """生成能耗数据记录"""
    records = []
    for i in range(count):
        dt = random_date(2025, 2026)
        records.append({
            "id": i + 1,
            "record_date": dt.strftime("%Y-%m-%d"),
            "total_power": round(random.uniform(3800, 5200), 2),
            "unit_power": round(random.uniform(0.28, 0.42), 4),
            "chemical_cost": round(random.uniform(0.05, 0.12), 4),
            "total_cost": round(random.uniform(0.35, 0.55), 4),
            "daily_output": round(random.uniform(10000, 14500), 2),
            "remark": random.choice(["", "单耗正常", "单耗偏高", "节能运行"]),
            "created_at": datetime.datetime.combine(dt, datetime.time(23, 30)).strftime("%Y-%m-%d %H:%M:%S"),
        })
    records.sort(key=lambda r: r["record_date"])
    for i, r in enumerate(records):
        r["id"] = i + 1
    return records

def generate_shift_schedule():
    """生成排班数据（2026年6月）"""
    records = []
    teams = ["甲班", "乙班", "丙班"]
    shifts = ["早班", "中班", "夜班"]
    members = {
        "甲班": ["张伟", "王磊", "刘洋"],
        "乙班": ["李娜", "陈静", "周洁"],
        "丙班": ["孙鹏", "赵强", "马丽"],
    }
    sid = 1
    # 6月有30天，每天3个班次
    for day in range(1, 31):
        team_idx = (day - 1) % 3
        for shift_idx, shift in enumerate(shifts):
            team = teams[(team_idx + shift_idx) % 3]
            records.append({
                "id": sid,
                "schedule_date": f"2026-06-{day:02d}",
                "shift": shift,
                "team_name": team,
                "leader": members[team][0],
                "members": "、".join(members[team]),
                "remark": "" if random.random() > 0.2 else random.choice(["调班", "培训日", "请假一人"]),
            })
            sid += 1
    return records

def generate_alarm_records(count=40):
    """生成报警记录"""
    records = []
    devices_map = {d["device_code"]: d for d in DEVICES}
    for i in range(count):
        dt = random_datetime(2026, 2026)
        create_ts = dt.strftime("%Y-%m-%d %H:%M:%S")
        alarm_type = random.choice(["water_quality", "water_quality", "device", "production"])
        alarm_level = random.choice(["紧急", "重要", "一般"])
        status = random.choices(["pending", "confirmed", "resolved"], weights=[0.2, 0.3, 0.5])[0]

        if alarm_type == "water_quality":
            indicator = random.choice(["pH 值", "浊度", "余氯", "COD", "氨氮"])
            point = random.choice(MONITOR_POINTS)
            source = f"{point}-{indicator}"
            desc = f"{point} {indicator}异常，当前值超出标准范围"
        elif alarm_type == "device":
            dev = random.choice(DEVICES)
            source = dev["device_code"]
            desc = f"{dev['device_name']} 发生故障"
        else:
            source = "生产调度"
            desc = "瞬时流量异常偏低"

        record = {
            "id": i + 1,
            "alarm_type": alarm_type,
            "alarm_level": alarm_level,
            "source": source,
            "description": desc,
            "status": status,
            "confirmed_by": "",
            "confirmed_at": "",
            "handling_note": "",
            "resolved_at": "",
            "created_at": create_ts,
        }

        if status in ["confirmed", "resolved"]:
            confirm_dt = dt + datetime.timedelta(minutes=random.randint(2, 60))
            record["confirmed_by"] = random.choice([u["real_name"] for u in USERS])
            record["confirmed_at"] = confirm_dt.strftime("%Y-%m-%d %H:%M:%S")
            record["handling_note"] = random.choice([
                "已通知值班人员现场确认",
                "立即调整加药量，持续观察",
                "切换备用设备运行",
                "已安排维修人员处理",
                "暂时恢复正常，继续监控",
            ])
            if status == "resolved":
                resolve_dt = confirm_dt + datetime.timedelta(hours=random.randint(1, 8))
                record["resolved_at"] = resolve_dt.strftime("%Y-%m-%d %H:%M:%S")

        records.append(record)

    records.sort(key=lambda r: r["created_at"])
    for i, r in enumerate(records):
        r["id"] = i + 1
    return records

def generate_operation_logs(count=30):
    """生成操作日志"""
    records = []
    actions = [
        "用户登录", "用户登录", "用户登录",
        "新增水质记录", "修改水质记录", "删除水质记录",
        "新增设备", "修改设备信息", "删除设备",
        "新增运行记录", "修改运行记录",
        "确认报警", "关闭报警",
        "修改密码", "修改系统配置",
    ]
    for i in range(count):
        dt = random_datetime(2026, 2026)
        user = random.choice(USERS)
        action = random.choice(actions)
        detail_map = {
            "用户登录": f"用户 {user['real_name']} 登录系统",
            "新增水质记录": f"在 {random.choice(MONITOR_POINTS)} 新增水质监测记录",
            "修改水质记录": f"修改 ID-{random.randint(1, 50)} 水质记录",
            "删除水质记录": f"删除 ID-{random.randint(1, 50)} 水质记录",
            "新增设备": f"新增设备 {random.choice(DEVICES)['device_name']}",
            "修改设备信息": f"修改 {random.choice(DEVICES)['device_name']} 设备信息",
            "删除设备": f"删除设备 ID-{random.randint(1, 10)}",
            "新增运行记录": f"新增 {random_date(2026, 2026)} 运行记录",
            "修改运行记录": f"修改 {random_date(2026, 2026)} 运行记录",
            "确认报警": f"确认报警 {random.sample(ALARM_RULES, 1)[0]['rule_name']}",
            "关闭报警": f"关闭报警 ID-{random.randint(1, 30)}",
            "修改密码": f"用户 {user['real_name']} 修改密码",
            "修改系统配置": f"修改 {random.choice(SYSTEM_CONFIG)['config_key']} 配置项",
        }
        records.append({
            "id": i + 1,
            "username": user["username"],
            "real_name": user["real_name"],
            "action": action,
            "detail": detail_map.get(action, "执行操作"),
            "ip_address": f"192.168.1.{random.randint(10, 200)}",
            "created_at": dt.strftime("%Y-%m-%d %H:%M:%S"),
        })
    records.sort(key=lambda r: r["created_at"])
    for i, r in enumerate(records):
        r["id"] = i + 1
    return records


def generate_area_water_usage():
    """生成区域用水监测数据（从5月10日到当前日期，每2小时一条）"""
    records = []
    sid = 1
    base_dt = datetime.datetime(2026, 5, 10, 0, 0, 0)
    now = datetime.datetime.now()
    total_hours = int((now - base_dt).total_seconds() / 3600) + 1
    step_hours = 2         # 每2小时一条

    for hour_offset in range(0, total_hours, step_hours):
        dt = base_dt + datetime.timedelta(hours=hour_offset)
        # 模拟用水峰谷：白天高，夜间低
        hour = dt.hour
        if 6 <= hour < 9:
            peak_factor = random.uniform(1.2, 1.5)  # 早高峰
        elif 11 <= hour < 14:
            peak_factor = random.uniform(1.1, 1.3)  # 午间
        elif 17 <= hour < 22:
            peak_factor = random.uniform(1.3, 1.6)  # 晚高峰
        elif 23 <= hour or hour < 5:
            peak_factor = random.uniform(0.3, 0.6)  # 夜间低谷
        else:
            peak_factor = random.uniform(0.8, 1.1)  # 平段

        for area in AREA_WATER_USAGE_CONFIG:
            # 工业区夜间用水相对稳定
            if "工业区" in area["area_name"] and (hour < 6 or hour >= 23):
                area_factor = random.uniform(0.7, 0.85)
            else:
                area_factor = peak_factor

            usage = round(area["base_usage"] / 12 * area_factor, 2)
            flow = round(area["base_flow"] * area_factor, 2)
            # 水压随用水量波动
            pressure = round(area["base_pressure"] * (0.9 + area_factor * 0.1), 3)

            records.append({
                "id": sid,
                "area_name": area["area_name"],
                "usage_amount": usage,
                "flow_rate": flow,
                "pressure": pressure,
                "record_time": dt.strftime("%Y-%m-%d %H:%M:%S"),
            })
            sid += 1

    return records


# ========== 写入 Excel ==========

def write_excel():
    wb = Workbook()

    # 样式定义
    header_font = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2B579A", end_color="2B579A", fill_type="solid")
    header_align = Alignment(horizontal="center", vertical="center")

    data_font = Font(name="微软雅黑", size=10)
    data_align = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center")

    thin_border = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )

    def write_sheet(ws, title, columns, rows):
        """通用写表函数"""
        # 写表头
        for col_idx, col_name in enumerate(columns, 1):
            cell = ws.cell(row=1, column=col_idx, value=col_name)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = thin_border

        # 写数据
        for row_idx, row_data in enumerate(rows, 2):
            for col_idx, col_key in enumerate(columns, 1):
                val = row_data.get(col_key, "")
                cell = ws.cell(row=row_idx, column=col_idx, value=val)
                cell.font = data_font
                cell.alignment = data_align if len(str(val)) < 15 else left_align
                cell.border = thin_border

        # 调整列宽
        for col_idx, col_name in enumerate(columns, 1):
            max_len = len(col_name)
            for row_idx in range(2, len(rows) + 2):
                val = ws.cell(row=row_idx, column=col_idx).value
                if val:
                    # 中文字符按2倍宽度计算
                    val_len = sum(2 if ord(c) > 127 else 1 for c in str(val))
                    max_len = max(max_len, val_len)
            ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = min(max_len + 4, 50)

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{chr(65 + len(columns) - 1)}{len(rows) + 1}"

    # ===== Sheet 1: 用户表 =====
    ws = wb.active
    ws.title = "用户表"
    cols = ["id", "username", "password", "real_name", "phone", "role", "is_active"]
    user_rows = []
    for idx, u in enumerate(USERS, 1):
        row = {"id": idx}
        for k in cols[1:]:
            row[k] = u[k]
        user_rows.append(row)
    write_sheet(ws, "用户表", cols, user_rows)

    # ===== Sheet 2: 设备分类 =====
    ws = wb.create_sheet("设备分类")
    cols = ["id", "name", "code", "description"]
    write_sheet(ws, "设备分类", cols, DEVICE_CATEGORIES)

    # ===== Sheet 3: 设备台账 =====
    ws = wb.create_sheet("设备台账")
    cols = ["device_code", "device_name", "category_id", "model", "location", "status", "install_date", "manufacturer", "remark"]
    write_sheet(ws, "设备台账", cols, DEVICES)

    # ===== Sheet 4: 水质标准 =====
    ws = wb.create_sheet("水质标准")
    cols = ["indicator", "indicator_name", "unit", "min_value", "max_value", "standard"]
    write_sheet(ws, "水质标准", cols, WATER_QUALITY_STANDARDS)

    # ===== Sheet 5: 水质监测记录 =====
    ws = wb.create_sheet("水质监测记录")
    water_records = generate_water_quality_records(300)
    cols = ["id", "point_name", "ph_value", "turbidity", "residual_chlorine", "cod", "ammonia_nitrogen", "total_bacteria", "monitor_time", "create_by"]
    write_sheet(ws, "水质监测记录", cols, water_records)

    # ===== Sheet 6: 设备维护记录 =====
    ws = wb.create_sheet("设备维护记录")
    maint_records = generate_device_maintenance(25)
    cols = ["id", "device_code", "device_name", "maintenance_type", "description", "maintenance_person", "maintenance_date", "cost", "remark"]
    write_sheet(ws, "设备维护记录", cols, maint_records)

    # ===== Sheet 7: 生产运行记录 =====
    ws = wb.create_sheet("生产运行记录")
    prod_records = generate_production_records(300)
    cols = ["id", "record_date", "shift", "team", "inlet_flow", "outlet_flow", "pac_dosage", "pam_dosage", "chlorine_dosage", "power_consumption", "operator", "remark"]
    write_sheet(ws, "生产运行记录", cols, prod_records)

    # ===== Sheet 8: 能耗数据 =====
    ws = wb.create_sheet("能耗数据")
    energy_records = generate_energy_consumption(180)
    cols = ["id", "record_date", "total_power", "unit_power", "chemical_cost", "total_cost", "daily_output", "remark"]
    write_sheet(ws, "能耗数据", cols, energy_records)

    # ===== Sheet 9: 排班表 =====
    ws = wb.create_sheet("排班表")
    shift_records = generate_shift_schedule()
    cols = ["id", "schedule_date", "shift", "team_name", "leader", "members", "remark"]
    write_sheet(ws, "排班表", cols, shift_records)

    # ===== Sheet 10: 报警规则 =====
    ws = wb.create_sheet("报警规则")
    cols = ["rule_name", "alarm_type", "alarm_level", "condition_desc", "is_active"]
    write_sheet(ws, "报警规则", cols, ALARM_RULES)

    # ===== Sheet 11: 报警记录 =====
    ws = wb.create_sheet("报警记录")
    alarm_records = generate_alarm_records(40)
    cols = ["id", "alarm_type", "alarm_level", "source", "description", "status", "confirmed_by", "confirmed_at", "handling_note", "resolved_at", "created_at"]
    write_sheet(ws, "报警记录", cols, alarm_records)

    # ===== Sheet 12: 操作日志 =====
    ws = wb.create_sheet("操作日志")
    log_records = generate_operation_logs(30)
    cols = ["id", "username", "real_name", "action", "detail", "ip_address", "created_at"]
    write_sheet(ws, "操作日志", cols, log_records)

    # ===== Sheet 13: 系统配置 =====
    ws = wb.create_sheet("系统配置")
    cols = ["config_key", "config_value", "description"]
    write_sheet(ws, "系统配置", cols, SYSTEM_CONFIG)

    # ===== Sheet 14: 区域用水数据 =====
    ws = wb.create_sheet("区域用水数据")
    area_records = generate_area_water_usage()
    cols = ["id", "area_name", "usage_amount", "flow_rate", "pressure", "record_time"]
    write_sheet(ws, "区域用水数据", cols, area_records)

    # 保存
    output_path = "D:\\Code\\PythonWork\\waterpro\\水厂智慧平台_模拟数据.xlsx"
    wb.save(output_path)
    print(f"[OK] 模拟数据已生成：{output_path}")
    print(f"   共 {len(wb.sheetnames)} 个工作表")

if __name__ == "__main__":
    write_excel()
