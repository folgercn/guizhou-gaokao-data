from admissions.view_parts.disclaimer import DISCLAIMER_VERSION


def disclaimer_context(request):
    return {
        "disclaimer_version": DISCLAIMER_VERSION,
    }
