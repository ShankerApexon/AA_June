import React, { useState } from "react";
import Button from "react-bootstrap/Button";
import Form from "react-bootstrap/Form";
import { url } from "../config";
import { useSelector } from "react-redux";

export const downloadFun = (blob, downloadFileName) => {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${downloadFileName}.zip`; // Set the desired file name
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(url);
};

export default function UploadUi() {
  const [btnDisables, setBtnDisables] = useState([true]);
  const email = useSelector((state) => state.email.value);

  const updateFileName = (i) => {
    const fileInput = document.getElementsByClassName("fileInput")[i];
    // console.log(fileInput.files[0]);

    if (fileInput.files[0]) {
      btnDisables[i] = false;
      setBtnDisables([...btnDisables]);
    } else {
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
    }
  };

  const qafMaven = (i) => {
    console.log("Processing Maven Document...");
    const file = document.getElementsByClassName(`fileInput`)[i].files[0];
    console.log(file);

    const typearray = file.name.split(".");
    const type = typearray[typearray.length - 1];
    if (file && (type === "docx" || type === "doc" || type === "xlsx" || type === "json")) {
      document.getElementsByClassName("fileInput")[i].disabled = true;
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
      console.log("file");
      document.getElementsByClassName("loader")[i].style.display = "block";
      const formData = new FormData();
      formData.append("document", file);
      formData.append("fileName", file.name);
      formData.append("email", email);

      fetch(`${url}qafProcess`, {
        method: "POST",
        body: formData,
      })
        .then((response) => response.json())
        .then((featureFiles) => {
          console.log(featureFiles);
          document.getElementsByClassName("messageDiv1")[i].innerHTML =
            "Wow!!!! Your Maven Test Suite is created..<br>" +
            "Hurray !!! The Feature File is also generated..";

          fetch(`${url}stepDef`, {
            method: "POST",
            body: JSON.stringify({ featureFiles, email }),
            headers: { "Content-Type": "application/json" },
          })
            .then((response) => response.blob())
            .then((blob) => {
              downloadFun(blob, featureFiles.newFileName);
              document.getElementsByClassName("loader")[i].style.display =
                "none";

              document.getElementsByClassName("messageDiv1")[i].innerHTML =
                "Wow!!!! Your Maven Test Suite is created..<br>" +
                "Hurray !!! The Feature File is also generated..<br>" +
                "Alas !!! Your Step Definition File along with Object Repo is now available";

              document.getElementsByClassName("messageDiv2")[i].innerHTML =
                `<b>TIPS</b>: <i>Kindly access the Test Suite at ${featureFiles.newFileName}.zip in your downloads folder<br>` +
                "Review and perform basic modifications. Your Suite is ready for execution.</i>";
              document.getElementById("loopDiv").style.display = "block";
              console.log("Processed Maven Document");
            })
            .catch((error) => {
              console.error("Error downloading file:", error);
            });
        })
        .catch((error) => {
          console.error("Error:", error);
        });
    } else {
      console.log("File Error");
      alert(
        "INVALID format! \nPlease upload a file in .doc/.docx formate only."
      );
    }
  };

  const javaSeleniumProcess = (i) => {
    console.log("Processing Java TestNG Document...");
    const file = document.getElementsByClassName(`fileInput`)[i].files[0];
    // console.log(file);

    const typearray = file.name.split(".");
    const type = typearray[typearray.length - 1];
    if (file && (type === "docx" || type === "doc" || type === "xlsx" || type === "json")) {
      document.getElementsByClassName("fileInput")[i].disabled = true;
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
      // console.log("file");
      document.getElementsByClassName("loader")[i].style.display = "block";

      const formData = new FormData();
      formData.append("document", file);
      formData.append("fileName", file.name);
      formData.append("email", email);
      fetch(`${url}javaSeleniumProcess`, {
        method: "POST",
        body: formData,
      })
        .then(response => response.blob())
        .then((blob) => {
          console.log(file.name.split(".")[0]);
          downloadFun(blob, file.name.split(".")[0]);
          document.getElementsByClassName("loader")[i].style.display = "none";
          document.getElementsByClassName("messageDiv1")[i].innerHTML =
            "Wow !!! Your Step Definition File is Generated Successfully";

          document.getElementsByClassName("messageDiv2")[i].innerHTML =
            `<b>TIPS</b>: <i>Kindly access the Test Suite at ${file.name.split(".")[0]}.zip in your downloads folder<br>` +
            "Review and perform basic modifications. Your Suite is ready for execution</i>";

          console.log("Processed Java TestNG Document");
          document.getElementById("loopDiv").style.display = "block";
        })
        .catch((error) => {
          console.error("Error:", error);
        });
    } else {
      console.log("File Error");
      alert(
        "INVALID format! \nPlease upload a file in .doc/.docx formate only."
      );
    }
  };

  const appiumJava = (i) => {
    console.log("Processing Appium Java Document...");
    const file = document.getElementsByClassName(`fileInput`)[i].files[0];
    console.log(file);

    const typearray = file.name.split(".");
    const type = typearray[typearray.length - 1];
    if (file && (type === "docx" || type === "doc" || type === "xlsx" || type === "json")) {
      document.getElementsByClassName("fileInput")[i].disabled = true;
      console.log("file");
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
      document.getElementsByClassName("loader")[i].style.display = "block";

      const formData = new FormData();
      formData.append("document", file);
      formData.append("fileName", file.name);
      formData.append("email", email);

      fetch(`${url}appiumJava`, {
        method: "POST",
        body: formData,
      })
        .then((response) => response.blob())
        .then((blob) => {
          console.log(file.name.split(".")[0]);
          downloadFun(blob, file.name.split(".")[0]);
          document.getElementsByClassName("loader")[i].style.display = "none";
          document.getElementsByClassName("messageDiv1")[i].innerHTML =
            "Wow !!! Your Appium Java Project is Generated Successfully";

          document.getElementsByClassName("messageDiv2")[i].innerHTML =
            `<b>TIPS</b>: <i>Kindly access the Project at ${file.name.split(".")[0]}.zip in your downloads folder<br>` +
            "Review and perform basic modifications. Your Project is ready for execution</i>";

          console.log("Processed Appium Java Document");
          document.getElementById("loopDiv").style.display = "block";
        })
        .catch((error) => {
          console.error("Error:", error);
        });
    } else {
      console.log("File Error");
      alert(
        "INVALID format! \nPlease upload a file in .doc/.docx formate only."
      );
    }
  };

  const cypressJS = (i) => {
    console.log("Processing Java TestNG Document...");
    const file = document.getElementsByClassName(`fileInput`)[i].files[0];
    // console.log(file);

    const typearray = file.name.split(".");
    const type = typearray[typearray.length - 1];
    if (file && (type === "docx" || type === "doc" || type === "xlsx")) {
      document.getElementsByClassName("fileInput")[i].disabled = true;
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
      // console.log("file");
      document.getElementsByClassName("loader")[i].style.display = "block";

      const formData = new FormData();
      formData.append("document", file);
      formData.append("fileName", file.name);
      formData.append("email", email);
      fetch(`${url}cypress`, {
        method: "POST",
        body: formData,
      })
        .then(response => response.blob())
        .then((blob) => {
          console.log(file.name.split(".")[0]);
          downloadFun(blob, file.name.split(".")[0]);
          document.getElementsByClassName("loader")[i].style.display = "none";
          document.getElementsByClassName("messageDiv1")[i].innerHTML =
            "Wow !!! Your Cypress File is Generated Successfully";

          document.getElementsByClassName("messageDiv2")[i].innerHTML =
            `<b>TIPS</b>: <i>Kindly access the Test Suite at ${file.name.split(".")[0]}.zip in your downloads folder<br>` +
            "Review and perform basic modifications. Your Suite is ready for execution</i>";

          console.log("Processed Java TestNG Document");
          document.getElementById("loopDiv").style.display = "block";
        })
        .catch((error) => {
          console.error("Error:", error);
        });
    } else {
      console.log("File Error");
      alert(
        "INVALID format! \nPlease upload a file in .doc/.docx formate only."
      );
    }
  };

  const testCase = (i) => {
    console.log("Processing Java Selenium Document...");
    const file = document.getElementsByClassName(`fileInput`)[i].files[0];
    // console.log(file);

    const typearray = file.name.split(".");
    const type = typearray[typearray.length - 1];
    if (file && (type === "docx" || type === "doc")) {
      document.getElementsByClassName("fileInput")[i].disabled = true;
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
      // console.log("file");
      document.getElementsByClassName("loader")[i].style.display = "block";

      const formData = new FormData();
      formData.append("document", file);
      formData.append("fileName", file.name);
      formData.append("email", email);
      fetch(`${url}testCase`, {
        method: "POST",
        body: formData,
      })
        .then(response => response.blob())
        .then((blob) => {
          console.log(file.name.split(".")[0]);
          downloadFun(blob, file.name.split(".")[0]);
          document.getElementsByClassName("loader")[i].style.display = "none";
          document.getElementsByClassName("messageDiv1")[i].innerHTML =
            "Wow !!! Your Test Case File is Generated Successfully";

          document.getElementsByClassName("messageDiv2")[i].innerHTML =
            `<b>TIPS</b>: <i>Kindly access the Test Case at ${file.name.split(".")[0]}.zip in your downloads folder<br>` +
            "Review and perform basic modifications.</i>";

          console.log("Processed Test Case Document");
          document.getElementById("loopDiv").style.display = "block";
        })
        .catch((error) => {
          console.error("Error:", error);
        });
    } else {
      console.log("File Error");
      alert(
        "INVALID format! \nPlease upload a file in .doc/.docx formate only."
      );
    }
  };

  const apiTestCase = (i) => {
    console.log("Processing Java Selenium Document...");
    const file = document.getElementsByClassName(`fileInput`)[i].files[0];
    // console.log(file);

    const typearray = file.name.split(".");
    const type = typearray[typearray.length - 1];
    if (file && (type === "docx" || type === "doc" || type === "xlsx" || type === "json")) {
      document.getElementsByClassName("fileInput")[i].disabled = true;
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
      // console.log("file");
      document.getElementsByClassName("loader")[i].style.display = "block";

      const formData = new FormData();
      formData.append("document", file);
      formData.append("fileName", file.name);
      formData.append("email", email);
      fetch(`${url}apiTestCase`, {
        method: "POST",
        body: formData,
      })
        .then(response => response.blob())
        .then((blob) => {
          console.log(file.name.split(".")[0]);
          downloadFun(blob, file.name.split(".")[0]);
          document.getElementsByClassName("loader")[i].style.display = "none";
          document.getElementsByClassName("messageDiv1")[i].innerHTML =
            "Wow !!! Your API TestCase File is Generated Successfully";

          document.getElementsByClassName("messageDiv2")[i].innerHTML =
            `<b>TIPS</b>: <i>Kindly access the Test Suite at ${file.name.split(".")[0]}.zip in your downloads folder<br>` +
            "Review and perform basic modifications.</i>";

          console.log("Processed Java Selenium Document");
          document.getElementById("loopDiv").style.display = "block";
        })
        .catch((error) => {
          console.error("Error:", error);
        });
    } else {
      console.log("File Error");
      alert(
        "INVALID format! \nPlease upload a file in .doc/.docx formate only."
      );
    }
  };

  const playwright = (i) => {
    console.log("Processing Playwright Document...");
    const file = document.getElementsByClassName(`fileInput`)[i].files[0];
    // console.log(file);

    const typearray = file.name.split(".");
    const type = typearray[typearray.length - 1];
    if (file && (type === "docx" || type === "doc" || type === "xlsx" || type === "json")) {
      document.getElementsByClassName("fileInput")[i].disabled = true;
      btnDisables[i] = true;
      setBtnDisables([...btnDisables]);
      // console.log("file");
      document.getElementsByClassName("loader")[i].style.display = "block";

      const formData = new FormData();
      formData.append("document", file);
      formData.append("fileName", file.name);
      formData.append("email", email);
      fetch(`${url}playwright`, {
        method: "POST",
        body: formData,
      })
        .then(response => response.blob())
        .then((blob) => {
          console.log(file.name.split(".")[0]);
          downloadFun(blob, file.name.split(".")[0]);
          document.getElementsByClassName("loader")[i].style.display = "none";
          document.getElementsByClassName("messageDiv1")[i].innerHTML =
            "Wow !!! Your File is Generated Successfully";

          document.getElementsByClassName("messageDiv2")[i].innerHTML =
            `<b>TIPS</b>: <i>Kindly access the Test Case at ${file.name.split(".")[0]}.zip in your downloads folder<br>` +
            "Review and perform basic modifications.</i>";

          console.log("Processed Test Case Document");
          document.getElementById("loopDiv").style.display = "block";
        })
        .catch((error) => {
          console.error("Error:", error);
        });
    } else {
      console.log("File Error");
      alert(
        "INVALID format! \nPlease upload a file in .doc/.docx formate only."
      );
    }
  };
  const yesFun = () => {
    setBtnDisables([...btnDisables, btnDisables.push(false)]);
    document.getElementById("loopDiv").style.display = "none";
  };

  const noFun = () => {
    document.getElementById("thanksDiv").innerHTML =
      "Thanks for using Parivartak.\nIf you have more scripts to generate you can come back again.\nHope you have wonderful time.\nWe look forward to connect with you next time.";
    document.getElementById("loopDiv").style.display = "none";
    setTimeout(window.close(), 2000);
  };

  const navButtons = [
    { text: "Open Source QAF", fun: (i) => qafMaven(i) },
    { text: "Selenium TestNG", fun: (i) => javaSeleniumProcess(i) },
    { text: "Appium Java", fun: (i) => appiumJava(i) },
    { text: "Cypress", fun: (i) => cypressJS(i) },
    { text: "Manual Test Case", fun: (i) => testCase(i) },
    { text: "API Test Case", fun: (i) => apiTestCase(i) },
    { text: "Playwright", fun: (i) => playwright(i) },
  ];

  const loopButtons = [
    { text: "Yes", fun: yesFun },
    { text: "No", fun: noFun },
  ];

  return (
    <>
      <h4
        style={{
          fontSize: "20px",
          padding: "10px 0px 10px 10px",
          backgroundColor: "#7772a74a",
        }}
      >
        Test Scripts From Existing Artifacts
      </h4>
      {btnDisables.map((btnDisable, i) => (
        <div
          key={i}
          style={{ width: "620px", margin: "auto", marginTop: "15px" }}
        >
          <Form.Group className="mb-2">
            <Form.Label className="fileNameLabel">
              Kindly Upload a Doc file for us to Process and Generate Automation
              Scripts
            </Form.Label>
            <Form.Control
              type="file"
              className="fileInput"
              // accept=".doc, .docx"
              onChange={() => updateFileName(i)}
            />
          </Form.Group>

          {/* For Button */}
          <Form.Label className="fileNameLabel">
            Kindly Choose a Framework from the below listed options
          </Form.Label>
          <div>
            {navButtons.map((navButton, x) => (
              <Button
                key={x}
                variant="primary"
                style={{
                  margin: "5px",
                  backgroundColor: "#7f778b",
                  color: "white",
                  // fontWeight: "bold",
                  border: "0px",
                }}
                disabled={btnDisable}
                onClick={() => {
                  navButton.fun(i);
                }}
              >
                {navButton.text}
              </Button>
            ))}
          </div>
          <div className="loader" />
          <div className="messageDiv1" style={{ marginTop: "10px" }} />
          <div className="messageDiv2" style={{ marginTop: "30px" }} />
        </div>
      ))}

      <div
        id="loopDiv"
        style={{
          width: "600px",
          margin: "auto",
          marginTop: "15px",
          display: "none",
          fontWeight: "bold",
        }}
      >
        Would you like to continue with further Script Generation
        <br />
        {loopButtons.map((loopButton, i) => (
          <Button
            key={i}
            variant="primary"
            style={{
              margin: "5px",
              background: "#1ce873",
              color: "black",
              border: "0px",
            }}
            onClick={loopButton.fun}
          >
            {loopButton.text}
          </Button>
        ))}
        <div id="thanksDiv" />
      </div>
    </>
  );
}
