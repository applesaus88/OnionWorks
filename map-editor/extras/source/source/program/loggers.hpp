#pragma once

#include <lib/log/svc_logger.hpp>
#include "build_mode.hpp"   // written by build.sh: APEX_RELEASE 1 = release build

#if APEX_RELEASE
/* Release build (the zip people download): no log text in the file at all - every Logging.Log call compiles to nothing,
   so its message strings are dropped (user 2026-10-17: "I want to remove as much as possible from them"). */
struct ApexNoLog { template <typename... A> inline void Log(const char*, A...) {} template <typename V> inline void VLog(const char*, V) {} inline bool IsEnabled() const { return false; } };
inline ApexNoLog Logging;
#else
/* Test build (installed in Ryujinx): the [apex] log lines are how every test is read. */
inline exl::log::LoggerMgr<
    exl::log::SvcLogger
> Logging;
#endif
