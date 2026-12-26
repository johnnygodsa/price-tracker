from itertools import pairwise

from price_tracker import cli, notify


def test_retries_429_and_5xx_with_honest_user_agent(shop, run):
    shop.failures = [429, 503]
    assert run().status == "ok"
    assert [status for _, _, status in shop.log] == [404, 429, 503, 200, 200, 200]
    assert shop.user_agents == {"price-tracker/0.1 (+https://github.com/johnnygodsa/price-tracker)"}


def test_persistent_errors_fail_the_run_without_changes(shop, run, store):
    run()
    shop.failures = [500] * 5
    result = run()
    assert result.status == "failed" and "after 5 attempts" in result.note
    assert all(p.misses == 0 for p in store.known("demo-store").values())


def test_403_is_not_retried(shop, run):
    shop.failures = [403]
    assert run().status == "failed"
    assert len(shop.log) == 2


def test_robots_disallow_is_obeyed(shop, run):
    shop.robots = "User-agent: *\nDisallow: /*?page="
    result = run()
    assert result.status == "failed" and "robots.txt disallows" in result.note
    assert all("?page=" not in path for _, path, _ in shop.log)


def test_rate_limit(shop, run):
    run({"requests_per_second": 5})
    times = [moment for moment, _, _ in shop.log]
    assert len(times) == 4
    assert min(b - a for a, b in pairwise(times)) >= 0.18


def test_unchanged_pages_use_conditional_requests(shop, run, store):
    run()
    assert run().products == 10
    assert [status for _, _, status in shop.log][-3:] == [304, 304, 304]
    assert store.rows("SELECT not_modified FROM runs ORDER BY id DESC")[0][0] == 3


def test_pagination_loop_terminates(shop, run):
    shop.loop = True
    result = run()
    assert (result.status, result.pages, result.products) == ("ok", 3, 10)
    assert "pagination loop" in result.note


def test_max_pages(run):
    result = run({"max_pages": 2})
    assert result.status == "suspicious" and "max_pages" in result.note


def test_cli_exit_codes_and_failing_webhook(shop, tmp_path, monkeypatch, capsys):
    import yaml

    config = tmp_path / "shop.yml"
    config.write_text(yaml.safe_dump(shop.config()), encoding="utf-8")
    command = ["run", str(config), "--db", str(tmp_path / "cli.db")]
    sent = []

    def refuse(url, **kwargs):
        sent.append(kwargs["json"])
        raise notify.httpx.ConnectError("down")

    monkeypatch.setattr(notify.httpx, "post", refuse)
    monkeypatch.setenv(cli.WEBHOOK_ENV, "http://127.0.0.1:9/hook")
    assert cli.main(command) == 0
    assert sent == []  # nothing changed, nothing sent
    shop.products[0]["price"] = "$11.00"
    assert cli.main(command) == 0
    assert sent[0]["counts"] == {"price_up": 1}
    assert "1 price_up" in capsys.readouterr().out
    shop.redesigned = True
    assert cli.main(command) == 3
    shop.failures = [404]
    assert cli.main(command) == 4
    config.write_text("name: broken", encoding="utf-8")
    assert cli.main(command) == 2
