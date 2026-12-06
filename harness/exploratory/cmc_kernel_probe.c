#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/userfaultfd.h>
#include <stdbool.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

int main(void) {
    long page = sysconf(_SC_PAGESIZE);
    if (page <= 0) return 3;
    void *old = mmap(NULL, (size_t)page, PROT_READ | PROT_WRITE,
                     MAP_SHARED | MAP_ANONYMOUS, -1, 0);
    bool mremap_ok = false;
    int remap_error = 0;
    if (old != MAP_FAILED) {
        void *moved = mremap(old, (size_t)page, (size_t)page,
                             MREMAP_MAYMOVE | MREMAP_DONTUNMAP, NULL);
        remap_error = moved == MAP_FAILED ? errno : 0;
        mremap_ok = moved != MAP_FAILED;
        munmap(old, (size_t)page);
        if (mremap_ok) munmap(moved, (size_t)page);
    } else remap_error = errno;

    int fd = (int)syscall(SYS_userfaultfd, O_CLOEXEC | UFFD_USER_MODE_ONLY);
    int open_error = fd < 0 ? errno : 0;
    int api_error = 0;
    struct uffdio_api api = {.api = UFFD_API, .features = 0, .ioctls = 0};
    bool api_ok = false;
    if (fd >= 0) {
        api_ok = ioctl(fd, UFFDIO_API, &api) == 0;
        api_error = api_ok ? 0 : errno;
        close(fd);
    }
    bool sigbus = api_ok && (api.features & UFFD_FEATURE_SIGBUS) != 0;
    printf("{\"scope\":\"kernel_feasibility_only\",\"mremap_dontunmap\":%s,"
           "\"mremap_errno\":%d,\"userfaultfd_open\":%s,\"open_errno\":%d,"
           "\"uffdio_api\":%s,\"api_errno\":%d,\"sigbus_feature\":%s,"
           "\"features\":%llu,\"required_features_available\":%s}\n",
           mremap_ok ? "true" : "false", remap_error,
           fd >= 0 ? "true" : "false", open_error,
           api_ok ? "true" : "false", api_error,
           sigbus ? "true" : "false", (unsigned long long)api.features,
           mremap_ok && sigbus ? "true" : "false");
    return mremap_ok && sigbus ? 0 : 2;
}
