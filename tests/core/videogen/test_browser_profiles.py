from core.videogen.browser_profiles import build_browser_profile_runtime


def test_build_browser_profile_runtime_returns_isolated_profile_data():
    runtime = build_browser_profile_runtime(
        "Browser Profile 2",
        port=9445,
        local_app_data="C:/Users/test/AppData/Local",
    )

    assert runtime.profile_name == "Browser Profile 2"
    assert runtime.profile_slug == "browser-profile-2"
    assert runtime.browser_port == 9445
    assert runtime.cdp_url == "http://127.0.0.1:9445"
    assert runtime.user_data_dir == "C:/Users/test/AppData/Local/arka/browser-cdp-browser-profile-2"
    assert runtime.credentials_payload() == {
        "cdp_url": "http://127.0.0.1:9445",
        "profile_name": "Browser Profile 2",
        "profile_slug": "browser-profile-2",
        "browser_port": 9445,
        "user_data_dir": "C:/Users/test/AppData/Local/arka/browser-cdp-browser-profile-2",
    }


def test_build_browser_profile_runtime_sanitizes_profile_name():
    runtime = build_browser_profile_runtime(
        "  Browser / Credits #2  ",
        port=9550,
        local_app_data="C:/Users/test/AppData/Local",
    )

    assert runtime.profile_slug == "browser-credits-2"
    assert runtime.user_data_dir.endswith("/arka/browser-cdp-browser-credits-2")


def test_build_browser_profile_runtime_supports_explicit_user_data_dir():
    runtime = build_browser_profile_runtime(
        "Browser Profile 1",
        port=9444,
        local_app_data="C:/Users/test/AppData/Local",
        user_data_dir="C:/Users/test/AppData/Local/arka/flow-cdp-profile",
    )

    assert runtime.profile_name == "Browser Profile 1"
    assert runtime.profile_slug == "browser-profile-1"
    assert runtime.user_data_dir == "C:/Users/test/AppData/Local/arka/flow-cdp-profile"
    assert runtime.credentials_payload()["user_data_dir"] == runtime.user_data_dir
