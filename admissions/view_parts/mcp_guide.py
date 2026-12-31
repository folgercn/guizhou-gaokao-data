import json
import os
from datetime import timedelta

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_ipv46_address
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from admissions.models import (
    AdmissionResult,
    CharterFact,
    College,
    EnrollmentPlan,
    McpTokenRequest,
    ScoreSegment,
    VerificationStatus,
)

MCP_TOOL_CATALOG = [
    {
        "name": "get_dataset_overview",
        "title": "数据集总览",
        "desc": "查看覆盖年份、物理/历史投档记录数、各年份可用批次及填报口径说明。",
    },
    {
        "name": "convert_score_and_rank",
        "title": "一分一段与跨年等效分",
        "desc": "输入分数或位次互查全省排名，并自动对照 2025/2026 同位次等效分。",
    },
    {
        "name": "query_college_admission",
        "title": "院校历年录取查询",
        "desc": "按校名或简称（如“贵大”“川大”“电子科大”）查 2025/2026 各专业分数与位次。",
    },
    {
        "name": "recommend_colleges_by_score_or_rank",
        "title": "冲稳保智能推荐",
        "desc": "按分数/位次均衡反推冲、稳、保高校与专业，支持省市、公办民办、985/211、专业关键词过滤。",
    },
    {
        "name": "search_majors_admission",
        "title": "按专业反查院校",
        "desc": "输入专业关键词反查在贵州招生的高校及其最低分/位次（默认按位次由高到低）。",
    },
    {
        "name": "get_college_profile",
        "title": "高校综合画像",
        "desc": "查看高校标签、官网、榜单排名、阳光高考专业满意度 Top10 及在黔招录概览。",
    },
    {
        "name": "get_college_charter_risks",
        "title": "章程避坑条款",
        "desc": "检索体检/色盲色弱限制、语种、单科线、转专业、专业调剂、校区、中外合作等条款。",
    },
    {
        "name": "query_enrollment_plans",
        "title": "2026 招生计划",
        "desc": "查询专业组代码、选科要求、计划人数、学费/年、学制、校区与调剂/限制备注。",
    },
]

MCP_EXAMPLE_PROMPTS = [
    "2026 贵州物理类 580 分大约全省多少名？相当于 2025 年多少分？",
    "查一下贵州大学 2025 和 2026 年物理类计算机相关专业的录取分数和位次。",
    "贵州物理 580 分想学计算机或软件工程，川渝和省内公办本科有哪些冲/稳/保选择？排除中外合作。",
    "帮我看看电子科技大学的排名、专业满意度最高的专业，以及在贵州物理类的招录位次范围。",
    "查一下某高校招生章程里对色盲色弱体检、外语语种和转专业有什么限制？",
]


class McpTokenRequestForm(forms.ModelForm):
    # 隐藏蜜罐字段，拦截自动填写的垃圾脚本
    website = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={"autocomplete": "off", "tabindex": "-1"}),
    )

    class Meta:
        model = McpTokenRequest
        fields = ["applicant_name", "email", "client_type", "purpose"]
        widgets = {
            "applicant_name": forms.TextInput(attrs={"placeholder": "例如：张先生 / 贵州考生家长"}),
            "email": forms.EmailInput(attrs={"placeholder": "用于接收专属只读 Token"}),
            "purpose": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "请简单说明你的使用场景（例如：孩子 2027 物理类备考、科研分析等）或留言",
                }
            ),
        }

    def clean_applicant_name(self):
        value = (self.cleaned_data.get("applicant_name") or "").strip()
        if len(value) < 2:
            raise forms.ValidationError("请填写至少 2 个字的称呼或姓名。")
        return value

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()

    def clean_purpose(self):
        value = (self.cleaned_data.get("purpose") or "").strip()
        if len(value) < 5:
            raise forms.ValidationError("请至少填写 5 个字的使用场景或留言。")
        if len(value) > 1000:
            raise forms.ValidationError("留言内容请控制在 1000 字以内。")
        return value


TRUSTED_PROXY_IPS = {"127.0.0.1", "::1"}


def _extract_client_ip(request) -> str | None:
    # 仅在来自本机 Nginx 反向代理时采信 X-Real-IP，避免直连场景被客户端伪造绕过限流
    remote_addr = (request.META.get("REMOTE_ADDR") or "").strip()
    if remote_addr in TRUSTED_PROXY_IPS:
        candidate = (request.META.get("HTTP_X_REAL_IP") or "").strip() or remote_addr
    else:
        candidate = remote_addr
    if not candidate:
        return None
    try:
        validate_ipv46_address(candidate)
        return candidate
    except ValidationError:
        return None


def _build_mcp_context(form: McpTokenRequestForm, submitted: bool = False) -> dict:
    endpoint_url = os.getenv("GAOKAO_MCP_PUBLIC_URL", "https://gaokao.d-gz.com/mcp").strip() or "https://gaokao.d-gz.com/mcp"
    config_json = json.dumps(
        {
            "mcpServers": {
                "guizhou-gaokao": {
                    "url": endpoint_url,
                    "headers": {
                        "Authorization": "Bearer <替换为你的真实Token>",
                    },
                }
            }
        },
        ensure_ascii=False,
        indent=2,
    )
    stats = {
        "admission_results": AdmissionResult.objects.count(),
        "score_segments": ScoreSegment.objects.count(),
        "active_colleges": College.objects.exclude(verification_status=VerificationStatus.REJECTED).count(),
        "enrollment_plans_2026": EnrollmentPlan.objects.filter(year=2026).count(),
        "charter_facts": CharterFact.objects.count(),
    }
    return {
        "endpoint_url": endpoint_url,
        "config_json": config_json,
        "stats": stats,
        "tools": MCP_TOOL_CATALOG,
        "examples": MCP_EXAMPLE_PROMPTS,
        "form": form,
        "submitted": submitted,
    }


def mcp_guide(request):
    if request.method == "POST":
        # 蜜罐命中时静默返回成功重定向，不落库
        if (request.POST.get("website") or "").strip():
            return redirect(f"{reverse('mcp_guide')}?submitted=1#apply")

        form = McpTokenRequestForm(request.POST)
        if not form.is_valid():
            return render(
                request,
                "admissions/mcp_guide.html",
                _build_mcp_context(form),
                status=400,
            )

        now = timezone.now()
        client_ip = _extract_client_ip(request)
        email = form.cleaned_data["email"]

        if client_ip:
            recent_ip_count = McpTokenRequest.objects.filter(
                request_ip=client_ip,
                created_at__gte=now - timedelta(hours=1),
            ).count()
            if recent_ip_count >= 5:
                form.add_error(None, "提交过于频繁，请 1 小时后再试。")
                return render(
                    request,
                    "admissions/mcp_guide.html",
                    _build_mcp_context(form),
                    status=429,
                )

        one_day_ago = now - timedelta(hours=24)
        email_qs = McpTokenRequest.objects.filter(email=email, created_at__gte=one_day_ago)
        if email_qs.filter(status=McpTokenRequest.Status.PENDING).exists() or email_qs.count() >= 2:
            form.add_error(None, "该邮箱已提交过申请，请勿重复提交，审核结果将通过邮件通知。")
            return render(
                request,
                "admissions/mcp_guide.html",
                _build_mcp_context(form),
                status=429,
            )

        instance = form.save(commit=False)
        instance.email = email
        instance.request_ip = client_ip
        instance.user_agent = (request.META.get("HTTP_USER_AGENT") or "")[:240]
        instance.save()
        return redirect(f"{reverse('mcp_guide')}?submitted=1#apply")

    submitted = request.GET.get("submitted") == "1"
    return render(
        request,
        "admissions/mcp_guide.html",
        _build_mcp_context(McpTokenRequestForm(), submitted=submitted),
    )
