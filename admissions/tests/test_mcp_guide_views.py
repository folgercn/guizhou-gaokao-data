import gzip
import shutil
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from admissions.models import McpAccessToken, McpTokenRequest
from admissions.services.public_dataset_exporter import export_public_dataset


class McpGuideViewTests(TestCase):
    def test_anonymous_get_mcp_guide_renders_endpoint_tools_and_form(self):
        response = self.client.get(reverse("mcp_guide"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "MCP 接入指南与 Token 申请")
        self.assertContains(response, "https://gaokao.d-gz.com/mcp")
        self.assertContains(response, "recommend_colleges_by_score_or_rank")
        self.assertContains(response, "query_college_admission")
        self.assertContains(response, "convert_score_and_rank")
        self.assertContains(response, "复制配置")
        self.assertContains(response, "提交申请")

    def test_login_page_links_to_mcp_guide(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("mcp_guide"))

    def test_valid_post_creates_request_and_never_leaks_to_public_page(self):
        response = self.client.post(
            reverse("mcp_guide"),
            {
                "applicant_name": "  李家长  ",
                "email": "  Parent@Example.COM ",
                "client_type": McpTokenRequest.ClientType.CURSOR,
                "purpose": "孩子 2027 贵州物理类备考使用，想接入 Cursor 查询位次。",
                "website": "",
            },
            HTTP_X_REAL_IP="203.0.113.10",
            HTTP_USER_AGENT="Mozilla/5.0 TestBrowser",
        )

        self.assertRedirects(response, f"{reverse('mcp_guide')}?submitted=1#apply", fetch_redirect_response=False)
        self.assertEqual(McpTokenRequest.objects.count(), 1)
        req = McpTokenRequest.objects.get()
        self.assertEqual(req.applicant_name, "李家长")
        self.assertEqual(req.email, "parent@example.com")
        self.assertEqual(req.client_type, McpTokenRequest.ClientType.CURSOR)
        self.assertEqual(req.status, McpTokenRequest.Status.PENDING)
        self.assertEqual(req.request_ip, "203.0.113.10")
        self.assertEqual(req.user_agent, "Mozilla/5.0 TestBrowser")

        # 回跳页面应显示成功提示，但绝不泄露已提交邮箱与留言
        follow = self.client.get(f"{reverse('mcp_guide')}?submitted=1")
        self.assertEqual(follow.status_code, 200)
        self.assertContains(follow, "已收到你的申请与留言")
        self.assertNotContains(follow, "parent@example.com")
        self.assertNotContains(follow, "孩子 2027 贵州物理类备考使用")

    def test_invalid_post_returns_400_without_saving(self):
        response = self.client.post(
            reverse("mcp_guide"),
            {
                "applicant_name": "李",
                "email": "not-an-email",
                "client_type": McpTokenRequest.ClientType.OTHER,
                "purpose": "太短",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(McpTokenRequest.objects.count(), 0)

    def test_honeypot_silently_discards_spam_without_saving(self):
        response = self.client.post(
            reverse("mcp_guide"),
            {
                "applicant_name": "垃圾机器人",
                "email": "bot@spam.test",
                "client_type": McpTokenRequest.ClientType.OTHER,
                "purpose": "buy cheap spam links right now",
                "website": "http://spam.test",
            },
        )
        self.assertRedirects(response, f"{reverse('mcp_guide')}?submitted=1#apply", fetch_redirect_response=False)
        self.assertEqual(McpTokenRequest.objects.count(), 0)

    def test_duplicate_email_and_ip_rate_limit_return_429(self):
        # 第一次正常提交
        res1 = self.client.post(
            reverse("mcp_guide"),
            {
                "applicant_name": "王同学",
                "email": "dup@example.com",
                "client_type": McpTokenRequest.ClientType.ANTIGRAVITY,
                "purpose": "申请测试贵州高考数据 MCP 查询能力。",
            },
            HTTP_X_REAL_IP="198.51.100.20",
        )
        self.assertEqual(res1.status_code, 302)

        # 同邮箱 24 小时内重复提交 -> 429
        res_dup = self.client.post(
            reverse("mcp_guide"),
            {
                "applicant_name": "王同学",
                "email": "DUP@example.com",
                "client_type": McpTokenRequest.ClientType.ANTIGRAVITY,
                "purpose": "再次申请测试贵州高考数据 MCP 查询能力。",
            },
            HTTP_X_REAL_IP="198.51.100.21",
        )
        self.assertEqual(res_dup.status_code, 429)
        self.assertEqual(McpTokenRequest.objects.count(), 1)

        # 同一 IP 1 小时内第 6 次提交（不同邮箱）-> 429
        for i in range(4):
            ok = self.client.post(
                reverse("mcp_guide"),
                {
                    "applicant_name": f"测试用户{i}",
                    "email": f"user{i}@example.com",
                    "client_type": McpTokenRequest.ClientType.OTHER,
                    "purpose": "用于贵州高考志愿填报参考分析。",
                },
                HTTP_X_REAL_IP="198.51.100.20",
            )
            self.assertEqual(ok.status_code, 302)
        res_ip_limit = self.client.post(
            reverse("mcp_guide"),
            {
                "applicant_name": "超限用户",
                "email": "overflow@example.com",
                "client_type": McpTokenRequest.ClientType.OTHER,
                "purpose": "用于贵州高考志愿填报参考分析。",
            },
            HTTP_X_REAL_IP="198.51.100.20",
        )
        self.assertEqual(res_ip_limit.status_code, 429)
        self.assertEqual(McpTokenRequest.objects.count(), 5)

    def test_admin_actions_update_status_and_handler(self):
        admin_user = get_user_model().objects.create_superuser(username="mcp-admin", email="admin@example.com", password="secret")
        req = McpTokenRequest.objects.create(
            applicant_name="赵先生",
            email="zhao@example.com",
            client_type=McpTokenRequest.ClientType.CHERRY_STUDIO,
            purpose="希望使用 Cherry Studio 查询 2026 位次。",
        )
        model_admin = admin.site._registry[McpTokenRequest]
        request = RequestFactory().get("/admin/admissions/mcptokenrequest/")
        request.user = admin_user

        model_admin.mark_approved(request, McpTokenRequest.objects.filter(id=req.id))
        req.refresh_from_db()
        self.assertEqual(req.status, McpTokenRequest.Status.APPROVED)
        self.assertEqual(req.handled_by, admin_user)
        self.assertIsNotNone(req.handled_at)

        model_admin.mark_rejected(request, McpTokenRequest.objects.filter(id=req.id))
        req.refresh_from_db()
        self.assertEqual(req.status, McpTokenRequest.Status.REJECTED)

        # 通过 save_model 修改状态时也应更新最新处理人和处理时间
        other_admin = get_user_model().objects.create_superuser(username="mcp-admin-2", email="admin2@example.com", password="secret")
        old_time = timezone.now() - timedelta(days=1)
        McpTokenRequest.objects.filter(id=req.id).update(handled_by=admin_user, handled_at=old_time)
        req.refresh_from_db()
        req.status = McpTokenRequest.Status.APPROVED
        form = model_admin.get_form(request)(
            data={
                "applicant_name": req.applicant_name,
                "email": req.email,
                "client_type": req.client_type,
                "purpose": req.purpose,
                "status": McpTokenRequest.Status.APPROVED,
                "admin_note": "复核通过",
            },
            instance=req,
        )
        form.changed_data.append("status")
        request.user = other_admin
        model_admin.save_model(request, req, form, change=True)
        req.refresh_from_db()
        self.assertEqual(req.handled_by, other_admin)
        self.assertGreater(req.handled_at, old_time)

    def test_untrusted_remote_addr_ignores_spoofed_x_real_ip(self):
        response = self.client.post(
            reverse("mcp_guide"),
            {
                "applicant_name": "直连测试",
                "email": "direct@example.com",
                "client_type": McpTokenRequest.ClientType.OTHER,
                "purpose": "测试直连时忽略伪造的代理头。",
            },
            REMOTE_ADDR="198.51.100.50",
            HTTP_X_REAL_IP="203.0.113.99",
        )
        self.assertEqual(response.status_code, 302)
        req = McpTokenRequest.objects.get(email="direct@example.com")
        self.assertEqual(req.request_ip, "198.51.100.50")

    def test_public_dataset_export_excludes_mcp_token_requests(self):
        secret_email = "private-applicant-never-export@example.com"
        req = McpTokenRequest.objects.create(
            applicant_name="保密申请人",
            email=secret_email,
            client_type=McpTokenRequest.ClientType.OTHER,
            purpose="这段私人申请留言绝对不能被公开导出。",
            created_at=timezone.now() - timedelta(minutes=1),
        )
        token_obj, raw_token = McpAccessToken.issue_token(
            label="保密令牌",
            email=secret_email,
            request_obj=req,
        )
        out_dir = Path(settings.BASE_DIR) / "tmp" / "test_mcp_export_isolation"
        try:
            export_public_dataset(output_dir=out_dir, include_site_db=True)
            gz_path = out_dir / "site_db" / "guizhou_gaokao_site_public.sql.gz"
            self.assertTrue(gz_path.exists())
            sql_text = gzip.decompress(gz_path.read_bytes()).decode("utf-8")
            self.assertNotIn("admissions_mcptokenrequest", sql_text)
            self.assertNotIn("admissions_mcpaccesstoken", sql_text)
            self.assertNotIn(secret_email, sql_text)
            self.assertNotIn(token_obj.token_hash, sql_text)
            self.assertNotIn(raw_token, sql_text)
            self.assertNotIn("这段私人申请留言绝对不能被公开导出", sql_text)
        finally:
            if out_dir.exists():
                shutil.rmtree(out_dir)

    def test_admin_approve_and_issue_token_and_manual_create_and_revoke(self):
        from django.contrib.messages.storage.fallback import FallbackStorage

        admin_user = get_user_model().objects.create_superuser(username="issuer-admin", email="issuer@example.com", password="secret")
        req = McpTokenRequest.objects.create(
            applicant_name="付测试",
            email="fu@example.com",
            client_type=McpTokenRequest.ClientType.ANTIGRAVITY,
            purpose="测试后台一键审批并生成专属 Token。",
        )
        rf = RequestFactory()
        request = rf.get("/admin/admissions/mcptokenrequest/")
        request.user = admin_user
        request.session = "session"
        request._messages = FallbackStorage(request)

        req_admin = admin.site._registry[McpTokenRequest]
        req_admin.approve_and_issue_token(request, McpTokenRequest.objects.filter(id=req.id))
        req.refresh_from_db()
        self.assertEqual(req.status, McpTokenRequest.Status.APPROVED)
        self.assertEqual(req.tokens.count(), 1)
        issued = req.tokens.first()
        self.assertTrue(issued.is_active)
        self.assertTrue(issued.token_prefix.startswith("gk_mcp_"))
        msgs = [str(m) for m in request._messages]
        self.assertTrue(any("gk_mcp_" in msg for msg in msgs))

        # 手动签发新令牌
        tok_admin = admin.site._registry[McpAccessToken]
        manual_req = rf.post("/admin/admissions/mcpaccesstoken/add/")
        manual_req.user = admin_user
        manual_req.session = "session"
        manual_req._messages = FallbackStorage(manual_req)
        manual_tok = McpAccessToken(label="手动签发朋友", email="friend@example.com", is_active=True)
        tok_admin.save_model(manual_req, manual_tok, form=None, change=False)
        self.assertTrue(manual_tok.token_prefix.startswith("gk_mcp_"))
        self.assertEqual(len(manual_tok.token_hash), 64)
        self.assertEqual(manual_tok.created_by, admin_user)
        manual_msgs = [str(m) for m in manual_req._messages]
        self.assertTrue(any("gk_mcp_" in msg for msg in manual_msgs))

        # 批量停用 / 启用
        tok_admin.revoke_tokens(manual_req, McpAccessToken.objects.filter(id=manual_tok.id))
        manual_tok.refresh_from_db()
        self.assertFalse(manual_tok.is_active)
        tok_admin.activate_tokens(manual_req, McpAccessToken.objects.filter(id=manual_tok.id))
        manual_tok.refresh_from_db()
        self.assertTrue(manual_tok.is_active)
