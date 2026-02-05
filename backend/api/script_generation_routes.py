from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from logger import putlog
from services.metrics_service import track_script_generation
from services.script_generation_service import (
    process_api_test_case,
    process_appium_java,
    process_appium_step_def,
    process_cypress,
    process_java_selenium,
    process_playwright,
    process_qaf,
    process_step_def,
    process_test_case,
)

log = putlog("ScriptGenerationRoutes")
router = APIRouter(prefix="/api", tags=["Script Generation"])


@router.post("/qaf-process")
async def qaf_process(
    document: UploadFile = File(...), fileName: str = Form(...), email: str = Form(...)
):
    try:
        log.info("QAF process API called...")
        file_buffer = await document.read()
        result = await process_qaf(file_buffer, fileName, email, cleanup_after_zip=True)
        try:
            track_script_generation(framework="qaf", test_case_count=1, username=email)
        except Exception as track_err:
            log.warning(f"Metrics tracking failed (non-fatal): {track_err}")
        return {
            "newFileName": result["newFileName"],
            "bot": result["bot"],
            "destinationFolder": result.get("destinationFolder"),
        }
    except ValueError as e:
        log.error(f"Validation error in QAF process: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in QAF process: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/step-def")
async def step_def(request: dict):
    try:
        log.info("stepDef API called...")
        email = request.get("email")
        feature_files_data = request.get("featureFiles", {})
        destination_folder = request.get("destinationFolder")
        zip_data = await process_step_def(
            email, feature_files_data, destination_folder, cleanup_after_zip=True
        )
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in step-def: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in step-def: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/java-selenium-process")
async def java_selenium_process(
    document: UploadFile = File(...), fileName: str = Form(...), email: str = Form(...)
):
    try:
        log.info("Java Selenium process API called...")
        file_buffer = await document.read()
        zip_data = await process_java_selenium(
            file_buffer, fileName, email, cleanup_after_zip=True
        )
        try:
            track_script_generation(framework="selenium", test_case_count=1, username=email)
        except Exception as track_err:
            log.warning(f"Metrics tracking failed (non-fatal): {track_err}")
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in Java Selenium process: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Java Selenium process: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/appium-java")
async def appium_java(
    document: UploadFile = File(...), fileName: str = Form(...), email: str = Form(...)
):
    try:
        log.info("Appium Java process API called...")
        file_buffer = await document.read()
        zip_data = await process_appium_java(
            file_buffer, fileName, email, cleanup_after_zip=True
        )
        try:
            track_script_generation(framework="appium", test_case_count=1, username=email)
        except Exception as track_err:
            log.warning(f"Metrics tracking failed (non-fatal): {track_err}")
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in Appium Java process: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Appium Java process: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/appium-step-def")
async def appium_step_def(request: dict):
    try:
        log.info("Appium stepDef API called...")
        destination_folder = request.get("destinationFolder")
        feature_files_data = request.get("featureFiles", {})
        if not destination_folder:
            raise HTTPException(status_code=400, detail="destinationFolder is required")
        zip_data = await process_appium_step_def(
            destination_folder, feature_files_data, cleanup_after_zip=True
        )
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in Appium step-def: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Appium step-def: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/cypress")
async def cypress(
    document: UploadFile = File(...), fileName: str = Form(...), email: str = Form(...)
):
    try:
        log.info("Cypress process API called...")
        file_buffer = await document.read()
        zip_data = await process_cypress(
            file_buffer, fileName, email, cleanup_after_zip=True
        )
        try:
            track_script_generation(framework="cypress", test_case_count=1, username=email)
        except Exception as track_err:
            log.warning(f"Metrics tracking failed (non-fatal): {track_err}")
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in Cypress process: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Cypress process: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/test-case")
async def test_case(
    document: UploadFile = File(...), fileName: str = Form(...), email: str = Form(...)
):
    try:
        log.info("Test Case process API called...")
        file_buffer = await document.read()
        zip_data = await process_test_case(
            file_buffer, fileName, email, cleanup_after_zip=True
        )
        try:
            track_script_generation(framework="manual", test_case_count=1, username=email)
        except Exception as track_err:
            log.warning(f"Metrics tracking failed (non-fatal): {track_err}")
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in Test Case process: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Test Case process: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/api-test-case")
async def api_test_case(
    document: UploadFile = File(...), fileName: str = Form(...), email: str = Form(...)
):
    try:
        log.info("API Test Case process API called...")
        file_buffer = await document.read()
        zip_data = await process_api_test_case(
            file_buffer, fileName, email, cleanup_after_zip=True
        )
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in API Test Case process: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in API Test Case process: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/playwright")
async def playwright(
    document: UploadFile = File(...), fileName: str = Form(...), email: str = Form(...)
):
    try:
        log.info("Playwright process API called...")
        file_buffer = await document.read()
        zip_data = await process_playwright(
            file_buffer, fileName, email, cleanup_after_zip=True
        )
        try:
            track_script_generation(framework="playwright", test_case_count=1, username=email)
        except Exception as track_err:
            log.warning(f"Metrics tracking failed (non-fatal): {track_err}")
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=project.zip"},
        )
    except ValueError as e:
        log.error(f"Validation error in Playwright process: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Playwright process: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
