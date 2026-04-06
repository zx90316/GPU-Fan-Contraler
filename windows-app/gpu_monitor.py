import os
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


def _find_nvidia_smi() -> str:
    """搜尋 nvidia-smi 執行檔路徑"""
    # 1. 先嘗試 PATH
    found = shutil.which("nvidia-smi")
    if found:
        return found

    # 2. 常見安裝路徑
    candidates = [
        os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe"),
        r"C:\Windows\System32\nvidia-smi.exe",
        r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path

    return "nvidia-smi"  # fallback


NVIDIA_SMI = _find_nvidia_smi()

QUERY_FIELDS = [
    "index", "name", "temperature.gpu", "utilization.gpu",
    "utilization.memory", "memory.total", "memory.used",
    "power.draw", "power.limit", "clocks.current.graphics",
    "clocks.current.memory", "fan.speed", "pstate"
]


@dataclass
class GPUInfo:
    """GPU 狀態資訊"""
    index: int = 0
    name: str = "Unknown"
    temperature: int = 0
    gpu_util: int = 0
    mem_util: int = 0
    mem_total: int = 0
    mem_used: int = 0
    power_draw: float = 0.0
    power_limit: float = 0.0
    clock_graphics: int = 0
    clock_memory: int = 0
    fan_speed: int = 0
    pstate: str = "N/A"


def _safe_int(s: str) -> int:
    try:
        return int(float(s.strip()))
    except (ValueError, TypeError):
        return 0


def _safe_float(s: str) -> float:
    try:
        return round(float(s.strip()), 1)
    except (ValueError, TypeError):
        return 0.0


class GPUMonitor:
    """NVIDIA GPU 監控器"""

    def __init__(self):
        self._available = False
        self._gpu_list: List[Tuple[int, str]] = []
        self._check_nvidia_smi()

    def _check_nvidia_smi(self):
        print(f"[GPU] 嘗試執行: {NVIDIA_SMI}")
        try:
            result = subprocess.run(
                [NVIDIA_SMI],
                capture_output=True, text=True, timeout=10,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            )
            if result.returncode == 0:
                self._available = True
                self._gpu_list = self._list_gpus()
                print(f"[GPU] nvidia-smi 可用，偵測到 {len(self._gpu_list)} 張 GPU")
            else:
                print(f"[GPU] nvidia-smi 回傳錯誤碼: {result.returncode}")
                print(f"[GPU] stderr: {result.stderr[:200]}")
        except FileNotFoundError:
            print(f"[GPU] 找不到 nvidia-smi: {NVIDIA_SMI}")
            self._available = False
        except subprocess.TimeoutExpired:
            print("[GPU] nvidia-smi 執行逾時")
            self._available = False
        except Exception as e:
            print(f"[GPU] nvidia-smi 例外: {e}")
            self._available = False

    @property
    def available(self) -> bool:
        return self._available

    @property
    def gpu_list(self) -> List[Tuple[int, str]]:
        """回傳 [(index, name), ...]"""
        return self._gpu_list

    def _list_gpus(self) -> List[Tuple[int, str]]:
        try:
            result = subprocess.run(
                [NVIDIA_SMI, "--query-gpu=index,name", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=5,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            )
            gpus = []
            for line in result.stdout.strip().split('\n'):
                line = line.strip()
                if line:
                    parts = line.split(',', 1)
                    gpus.append((_safe_int(parts[0]), parts[1].strip()))
            return gpus
        except Exception:
            return []

    def query(self, gpu_index: int = 0) -> Optional[GPUInfo]:
        """查詢指定 GPU 的即時資訊"""
        if not self._available:
            return None

        try:
            fields = ",".join(QUERY_FIELDS)
            result = subprocess.run(
                [NVIDIA_SMI, f"--id={gpu_index}",
                 f"--query-gpu={fields}",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            )
            if result.returncode != 0:
                return None

            line = result.stdout.strip()
            if not line:
                return None

            v = [x.strip() for x in line.split(',')]
            if len(v) < 13:
                return None

            return GPUInfo(
                index=_safe_int(v[0]),
                name=v[1],
                temperature=_safe_int(v[2]),
                gpu_util=_safe_int(v[3]),
                mem_util=_safe_int(v[4]),
                mem_total=_safe_int(v[5]),
                mem_used=_safe_int(v[6]),
                power_draw=_safe_float(v[7]),
                power_limit=_safe_float(v[8]),
                clock_graphics=_safe_int(v[9]),
                clock_memory=_safe_int(v[10]),
                fan_speed=_safe_int(v[11]),
                pstate=v[12],
            )
        except Exception as e:
            print(f"[GPU] 查詢失敗: {e}")
            return None
