//! Linux PAM-only authentication wrapper for `juno-lock`.
//!
//! Security Guardrail (`rules.md`):
//! - ZERO hardcoded passwords, PINs, or backdoor unlock phrases.
//! - Authenticates strictly against the local OS account via Linux PAM (`libpam`).
//! - Zeros passphrase bytes from memory immediately after `pam_authenticate`.

use std::env;

/// Resolve the current OS username from the environment or passwd database.
pub fn current_username() -> String {
    if let Ok(user) = env::var("USER") {
        if !user.trim().is_empty() {
            return user;
        }
    }
    if let Ok(user) = env::var("LOGNAME") {
        if !user.trim().is_empty() {
            return user;
        }
    }
    #[cfg(target_os = "linux")]
    unsafe {
        let uid = libc::geteuid();
        let pw = libc::getpwuid(uid);
        if !pw.is_null() && !(*pw).pw_name.is_null() {
            return std::ffi::CStr::from_ptr((*pw).pw_name)
                .to_string_lossy()
                .into_owned();
        }
    }
    "user".to_string()
}

#[cfg(target_os = "linux")]
mod linux_pam {
    use libc::{c_char, c_int, c_void, calloc, strdup};
    use std::ffi::{CStr, CString};
    use std::ptr;

    const PAM_SUCCESS: c_int = 0;
    const PAM_PROMPT_ECHO_OFF: c_int = 1;
    const PAM_PROMPT_ECHO_ON: c_int = 2;

    #[repr(C)]
    struct PamHandle {
        _private: [u8; 0],
    }

    #[repr(C)]
    struct PamMessage {
        msg_style: c_int,
        msg: *const c_char,
    }

    #[repr(C)]
    struct PamResponse {
        resp: *mut c_char,
        resp_retcode: c_int,
    }

    type PamConvFn = unsafe extern "C" fn(
        num_msg: c_int,
        msg: *mut *const PamMessage,
        resp: *mut *mut PamResponse,
        appdata_ptr: *mut c_void,
    ) -> c_int;

    #[repr(C)]
    struct PamConv {
        conv: PamConvFn,
        appdata_ptr: *mut c_void,
    }

    extern "C" {
        fn pam_start(
            service_name: *const c_char,
            user: *const c_char,
            pam_conversation: *const PamConv,
            pamh: *mut *mut PamHandle,
        ) -> c_int;
        fn pam_authenticate(pamh: *mut PamHandle, flags: c_int) -> c_int;
        fn pam_acct_mgmt(pamh: *mut PamHandle, flags: c_int) -> c_int;
        fn pam_end(pamh: *mut PamHandle, pam_status: c_int) -> c_int;
    }

    unsafe extern "C" fn converse(
        num_msg: c_int,
        msg: *mut *const PamMessage,
        resp: *mut *mut PamResponse,
        appdata_ptr: *mut c_void,
    ) -> c_int {
        if num_msg <= 0 || resp.is_null() || appdata_ptr.is_null() {
            return 1;
        }
        let replies = calloc(num_msg as usize, std::mem::size_of::<PamResponse>()) as *mut PamResponse;
        if replies.is_null() {
            return 1;
        }
        let secret_ptr = appdata_ptr as *const c_char;
        for i in 0..num_msg as isize {
            let m = *msg.offset(i);
            if !m.is_null()
                && ((*m).msg_style == PAM_PROMPT_ECHO_OFF || (*m).msg_style == PAM_PROMPT_ECHO_ON)
            {
                let dup = strdup(secret_ptr);
                if dup.is_null() {
                    return 1;
                }
                (*replies.offset(i)).resp = dup;
                (*replies.offset(i)).resp_retcode = 0;
            }
        }
        *resp = replies;
        PAM_SUCCESS
    }

    pub fn authenticate(username: &str, passphrase: &str) -> Result<(), String> {
        let service = CString::new("login").map_err(|_| "Invalid PAM service".to_string())?;
        let user = CString::new(username).map_err(|_| "Invalid username".to_string())?;
        let mut secret_bytes = passphrase.as_bytes().to_vec();
        secret_bytes.push(0);
        let conv = PamConv {
            conv: converse,
            appdata_ptr: secret_bytes.as_ptr() as *mut c_void,
        };

        let mut pamh: *mut PamHandle = ptr::null_mut();
        let result = unsafe {
            let rc_start = pam_start(service.as_ptr(), user.as_ptr(), &conv, &mut pamh);
            if rc_start != PAM_SUCCESS || pamh.is_null() {
                Err("PAM initialization failed".to_string())
            } else {
                let rc_auth = pam_authenticate(pamh, 0);
                let rc_acct = if rc_auth == PAM_SUCCESS {
                    pam_acct_mgmt(pamh, 0)
                } else {
                    rc_auth
                };
                let _ = pam_end(pamh, rc_acct);
                if rc_acct == PAM_SUCCESS {
                    Ok(())
                } else {
                    Err("Authentication failed".to_string())
                }
            }
        };

        // Zero passphrase buffer before releasing memory
        for b in &mut secret_bytes {
            unsafe {
                ptr::write_volatile(b, 0);
            }
        }
        let _ = CStr::from_bytes_with_nul(&[0]);
        result
    }
}

/// Authenticate strictly against Linux PAM. Never compares against hardcoded secrets.
pub fn verify_passphrase(username: &str, passphrase: &str) -> Result<(), String> {
    if passphrase.is_empty() {
        return Err("Enter your device passphrase".to_string());
    }
    #[cfg(target_os = "linux")]
    {
        return linux_pam::authenticate(username, passphrase);
    }
    #[cfg(not(target_os = "linux"))]
    {
        let _ = username;
        Err("PAM authentication is only available on Linux".to_string())
    }
}
