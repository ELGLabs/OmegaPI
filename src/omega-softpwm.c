// SPDX-License-Identifier: GPL-2.0-only
// PWM worker for an already owned GPIO. No device lookup or register access.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <limits.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t stopping;

static void stop(int signal_number)
{
    (void)signal_number;
    stopping = 1;
}

static long number(const char *text, long low, long high)
{
    char *end;
    errno = 0;
    long value = strtol(text, &end, 10);
    if (errno || *end || !*text || value < low || value > high)
        exit(2);
    return value;
}

static int output(int fd, char level)
{
    return lseek(fd, 0, SEEK_SET) != 0 || write(fd, &level, 1) != 1;
}

static int advance(struct timespec *deadline, long ns)
{
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now))
        return -1;
    deadline->tv_nsec += ns;
    if (deadline->tv_nsec >= 1000000000L) {
        deadline->tv_nsec -= 1000000000L;
        deadline->tv_sec++;
    }
    // Skip lost time instead of generating a burst of catch-up pulses.
    if (now.tv_sec > deadline->tv_sec ||
        (now.tv_sec == deadline->tv_sec && now.tv_nsec >= deadline->tv_nsec)) {
        *deadline = now;
        return 0;
    }
    int error;
    do {
        error = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, deadline, NULL);
    } while (error == EINTR && !stopping);
    return error;
}

int main(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("Use fast-gpio pwm PIN HZ PERCENT. Stop with fast-gpio set PIN 0.");
        return 0;
    }
    if (argc != 5)
        return 2;
    int line = number(argv[1], 3, INT_MAX);
    int control = number(argv[2], 3, INT_MAX);
    long hz = number(argv[3], 1, 1000);
    long duty = number(argv[4], 1, 99);
    long period = 1000000000L / hz;
    long high = (int64_t)period * duty / 100;
    long low = period - high;
    if (high < 100000 || low < 100000 || line == control)
        return 2;
    struct sigaction action = {.sa_handler = stop};
    sigemptyset(&action.sa_mask);
    if (sigaction(SIGTERM, &action, NULL) || sigaction(SIGINT, &action, NULL) ||
        sigaction(SIGPIPE, &action, NULL))
        return 1;
    struct timespec deadline;
    struct stat info;
    if (clock_gettime(CLOCK_MONOTONIC, &deadline))
        return 1;
    int started = 0;
    while (!stopping && !fstat(control, &info) && info.st_nlink == 1) {
        if (output(line, '1'))
            break;
        if (!started) {
            if (write(STDOUT_FILENO, "1", 1) != 1)
                break;
            close(STDOUT_FILENO);
            started = 1;
        }
        if (advance(&deadline, high) || output(line, '0') || advance(&deadline, low))
            break;
    }
    output(line, '0');
    close(line);
    close(control);
    return started ? 0 : 1;
}
