import React, { useState } from "react";
import Form from "react-bootstrap/Form";
import Button from "react-bootstrap/Button";
import Table from "react-bootstrap/Table";
import { url } from "../config";
import "../App.css";
import { useSelector } from "react-redux";
import { downloadFun } from "../components/UploadUi";

export const tableFields = {
  background: "local",
  color: "antiquewhite",
  border: "0px",
};

export default function NewForm() {
  const [btnDisable, setBtnDisable] = useState(true);
  const [filedDisable, setFiledDisable] = useState(false);
  const email = useSelector((state) => state.email.value);

  const [testName, setTestName] = useState("");

  const [data, setData] = useState([
    {
      sDesc: "",
      iData: "",
      eOutcome: "",
      btnDisable: true,
    },
  ]);

  const handleFormChange = (e, i) => {
    data[i][e.target.name] = e.target.value;

    data[i]["sDesc"].length && data[i]["eOutcome"].length
      ? (data[i]["btnDisable"] = false)
      : (data[i]["btnDisable"] = true);

    data[0]["sDesc"].length && data[0]["eOutcome"].length && testName.length
      ? setBtnDisable(false)
      : setBtnDisable(true);

    setData([...data]);

    console.log(data);
  };

  const onAdd = () => {
    setData([
      ...data,
      {
        sDesc: "",
        iData: "",
        eOutcome: "",
        btnDisable: true,
      },
    ]);
  };

  const onCancel = (i) => {
    console.log(i);
    data[i] = {
      sDesc: "",
      iData: "",
      eOutcome: "",
      btnDisable: false,
    };

    console.log(data);
    if (i === 0) setBtnDisable(true);
    setData([...data]);
  };

  const onSubmit = () => {
    document.getElementsByClassName("loader")[0].style.display = "block";
    data.map((data) => (data.btnDisable = true));
    document.getElementById(window.event.target.id).disabled = true;
    setFiledDisable(true);

    const formData = data;

    fetch(`${url}submit`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email, name: testName, data: formData }),
    })
    .then((res) => res.blob())
    .then((blob) => {
      downloadFun(blob, testName);
        document.getElementsByClassName("loader")[0].style.display = "none";
        document.getElementById("messageDiv").value =
          "Your Data is Saved for Script Generation \nYou can't Edit it now";
        console.log("Processed Document");
      })
      .catch((error) => {
        console.error("Error:", error);
      });
  };

  const onQAFGenerateCode = () => {
    document.getElementById(window.event.target.id).disabled = true;
    // document.getElementById("messageDiv").disabled = false;
    console.log("Processing Document...");
    console.log(data);

    document.getElementsByClassName("loader")[0].style.display = "block";
    const formData = data;

    fetch(`${url}onTheFlyQaf`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email, name: testName, data: formData }),
    })
      .then((res) => res.blob())
      .then((blob) => {
        downloadFun(blob, testName);
        console.log(1, blob.newFileName);
        document.getElementsByClassName("loader")[0].style.display = "none";
        document.getElementById("messageDiv").value = `
        Hurray !!! The Feature File is generated..\n
        Alas !!! Your Step Definition File along with Object Repo is now available\n\n
        TIPS: Kindly access the Test Suite at ${testName}.zip in your downloads folder\n
        Review and perform basic modifications. Your Suite is ready for execution.`

        console.log("Processed Document");
      })
      .catch((error) => {
        console.error("Error:", error);
      });

    setFiledDisable(true);
  };

  const onSeleniumGenerateCode = () => {
    document.getElementById(window.event.target.id).disabled = true;
    // document.getElementById("messageDiv").disabled = false;
    console.log("Processing Document...");
    console.log(data);

    document.getElementsByClassName("loader")[0].style.display = "block";
    const formData = data;

    fetch(`${url}onTheFlySeleniumJava`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email, name: testName, data: formData }),
    })
      .then((res) => res.json())
      .then((res) => {
        console.log(1, res.bot);
        document.getElementsByClassName("loader")[0].style.display = "none";
        document.getElementById("messageDiv").value = res.bot;

        console.log("Processed Document");
      })
      .catch((error) => {
        console.error("Error:", error);
      });

    setFiledDisable(true);
  };

  const rowButtons = [
    // { text: "Add New Step", id: "addStepBtn", fun: (i) => onAdd(i) },
    { text: "Cancel", id: "cancelBtn", fun: (i) => onCancel(i) },
  ];

  const tableButtons = [
    { text: "Add New Step", id: "addStepBtn", fun: onAdd },
    { text: "Download TestCase", id: "submitBtn", fun: onSubmit },
    { text: "Open Source QAF", id: "generateCodeBtn", fun: onQAFGenerateCode },
    {
      text: "Selenium TestNG",
      id: "generateSeleniumCodeBtn",
      fun: onSeleniumGenerateCode,
    },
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
        Generate New Scripts
      </h4>
      <Form.Group
        className="mb-3"
        style={{
          marginLeft: "20px",
          width: "250px",
        }}
      >
        <Form.Label>Test Case Name</Form.Label>
        <Form.Control
          type="text"
          name="name"
          style={{ /*...tableFields,*/ border: "1px solid white" }}
          disabled={filedDisable}
          placeholder="Enter Test Case Name"
          value={testName}
          onChange={() => {
            setTestName(window.event.target.value);
            data[0]["sDesc"].length &&
            data[0]["eOutcome"].length &&
            window.event.target.value.length
              ? setBtnDisable(false)
              : setBtnDisable(true);
          }}
        />
      </Form.Group>
      <Table
        striped
        bordered
        hover
        // variant="dark"
        style={{
          marginLeft: "20px",
          width: "98%",
        }}
      >
        <thead>
          <tr>
            <th>Step No</th>
            <th>Step Description</th>
            <th>Input Data</th>
            <th>Expected Outcome</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {data.map((data, i) => (
            <tr key={i}>
              <td style={{ width: "80px" }}>
                <Form.Control /*style={tableFields}*/ disabled value={i + 1} />
                {/* {i + 1} */}
              </td>
              <td>
                <Form.Control
                  type="text"
                  as="textarea"
                  // rows={2}
                  name="sDesc"
                  disabled={filedDisable}
                  placeholder="Enter Step Description"
                  value={data.sDesc}
                  // style={tableFields}
                  onChange={() => handleFormChange(window.event, i)}
                />
              </td>
              <td>
                <Form.Control
                  type="text"
                  as="textarea"
                  // rows={2}
                  name="iData"
                  disabled={filedDisable}
                  placeholder="Enter Input Data"
                  value={data.iData}
                  // style={tableFields}
                  onChange={() => handleFormChange(window.event, i)}
                />
              </td>
              <td>
                <Form.Control
                  type="text"
                  as="textarea"
                  // rows={2}
                  name="eOutcome"
                  disabled={filedDisable}
                  // style={tableFields}
                  placeholder="Enter Expected Outcome"
                  value={data.eOutcome}
                  onChange={() => handleFormChange(window.event, i)}
                />
              </td>
              <td style={{ width: "20px" }}>
                {rowButtons.map((rowButton, j) => (
                  <Button
                    key={j}
                    id={rowButton.id}
                    variant="primary"
                    disabled={data.btnDisable}
                    style={{
                      backgroundColor: "#7f778b",
                      color: "white",
                      border: "0px",
                    }}
                    onClick={() => rowButton.fun(i)}
                  >
                    {rowButton.text}
                  </Button>
                ))}
              </td>
            </tr>
          ))}
        </tbody>
      </Table>
      <div
        style={{
          marginLeft: "20px",
          marginRight: "20px",
        }}
      >
        {tableButtons.map((tableButton, i) => (
          <Button
            variant="primary"
            disabled={btnDisable}
            key={i}
            id={tableButton.id}
            style={{
              margin: "5px",
              marginTop: "0px",
              backgroundColor: "#7f778b",
              color: "white",
              border: "0px",
            }}
            onClick={tableButton.fun}
          >
            {tableButton.text}
          </Button>
        ))}
        <div>
          <div className="loader" />
          <Form.Control
            id="messageDiv"
            as="textarea"
            rows={5}
            column={10}
            disabled
            style={{
              marginTop: "10px",
              width: "600px",
              border: "1px solid black",
            }}
          />
        </div>
      </div>
    </>
  );
}
