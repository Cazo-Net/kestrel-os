/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once

#include <cstdlib>
#include <sys/types.h>
#include <xcb/res.h>

/* The process behind an X11 window as the X server knows it. What the window says about
 * itself can be wrong or a lie. 0 if the server doesn't know. */
inline pid_t x11Pid(xcb_connection_t *x, xcb_window_t window)
{
    if (!x || !window) {
        return 0;
    }
    const xcb_res_client_id_spec_t spec{window, XCB_RES_CLIENT_ID_MASK_LOCAL_CLIENT_PID};
    auto *reply = xcb_res_query_client_ids_reply(x, xcb_res_query_client_ids(x, 1, &spec), nullptr);
    pid_t pid = 0;
    if (reply) {
        for (auto it = xcb_res_query_client_ids_ids_iterator(reply); it.rem; xcb_res_client_id_value_next(&it)) {
            if ((it.data->spec.mask & XCB_RES_CLIENT_ID_MASK_LOCAL_CLIENT_PID) && it.data->length >= 4) {
                pid = pid_t(*xcb_res_client_id_value_value(it.data));
            }
        }
        free(reply);
    }
    return pid;
}
