import subprocess
import time
from datetime import datetime

import psutil


def get_gpu_memory_usage():
    try:
        result = subprocess.run(
            ['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'],
            stdout=subprocess.PIPE
        )
        output = result.stdout.decode('utf-8').strip()

        memory_used_mib = int(output.split()[5])

        memory_used_gb = memory_used_mib / 1024

        return memory_used_gb

    except Exception as e:
        print(f"Error retrieving GPU memory usage: {e}")
        return None


def get_cpu_usage():
    try:
        return psutil.cpu_percent()

    except Exception as e:
        print(f"Error retrieving CPU usage: {e}")
        return None


def get_memory_usage():
    try:
        memory = psutil.virtual_memory()
        memory_used_gb = memory.used / (1024 ** 3)

        return memory_used_gb

    except Exception as e:
        print(f"Error retrieving memory usage: {e}")
        return None


if __name__ == "__main__":
    last_gpu_memory_usage = None
    last_cpu_usage = None
    last_memory_usage = None

    with open('system_usage_log.txt', 'a') as log_file:
        try:
            while True:
                gpu_memory_usage = get_gpu_memory_usage()
                cpu_usage = get_cpu_usage()
                memory_usage = get_memory_usage()

                if (
                    gpu_memory_usage is not None and
                    cpu_usage is not None and
                    memory_usage is not None and
                    (
                        gpu_memory_usage != last_gpu_memory_usage or
                        cpu_usage != last_cpu_usage or
                        memory_usage != last_memory_usage
                    )
                ):
                    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    log_entry = (
                        f"{current_time} - GPU Memory Usage: {gpu_memory_usage:.2f} GB - "
                        f"CPU Usage: {cpu_usage:.2f}% - "
                        f"Memory Usage: {memory_usage:.2f} GB\n"
                    )
                    log_file.write(log_entry)
                    log_file.flush()
                    last_gpu_memory_usage = gpu_memory_usage
                    last_cpu_usage = cpu_usage
                    last_memory_usage = memory_usage

                time.sleep(1)

        except KeyboardInterrupt:
            print("\nMonitoring stopped by user.")
