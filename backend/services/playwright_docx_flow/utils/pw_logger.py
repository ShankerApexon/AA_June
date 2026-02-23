from logger import putlog


def get_logger(name: str):
    return putlog(f"PW_DocxFlow.{name}")
