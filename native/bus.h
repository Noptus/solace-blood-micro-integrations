#ifndef MI_BUS_H
#define MI_BUS_H
#include <stddef.h>
#include <stdint.h>

// One session and one consuming thread per process. All buffers are caller-owned.
#define MI_CAP 131072
int32_t mi_open(const uint8_t *topic, size_t size, uint32_t port);
int32_t mi_receive(uint8_t *data, size_t capacity);
int32_t mi_publish(const uint8_t *data, size_t size);
int32_t mi_finish(void);

// Used only by the independent traffic generator.
int mi_probe_open(uint32_t port);
void mi_inject(const char *topic, const char *input, uint64_t id);
uint64_t mi_collect(uint64_t id, const char *expected, int echo);
uint64_t mi_confirm(void);
uint64_t mi_now(void);
#endif
