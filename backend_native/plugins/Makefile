CC ?= gcc
CFLAGS ?= -O3 -shared -fPIC -Wall -Wextra -I.

all: libshuangji_accel_gpu.so libshuangji_accel_npu.so

libshuangji_accel_gpu.so: example_gpu_plugin.c shuangji_accel_plugin.h
	$(CC) $(CFLAGS) -o $@ example_gpu_plugin.c

libshuangji_accel_npu.so: example_gpu_plugin.c shuangji_accel_plugin.h
	$(CC) $(CFLAGS) -DSHUANGJI_EXAMPLE_KIND='"npu:reference-cpu-shim"' -o $@ example_gpu_plugin.c

clean:
	rm -f libshuangji_accel_gpu.so libshuangji_accel_npu.so

.PHONY: all clean
