import React, { useState, useEffect } from "react";
import "bootstrap/dist/css/bootstrap.min.css";
import Card from "react-bootstrap/Card";
import Table from "react-bootstrap/Table";
import ListGroup from "react-bootstrap/ListGroup";
import { Pie } from "react-chartjs-2";
import { Chart as ChartJS, ArcElement, Tooltip, Legend } from "chart.js";
import ChartDataLabels from "chartjs-plugin-datalabels";
import { url } from "../config";
import { useSelector } from "react-redux";

ChartJS.register(ArcElement, Tooltip, Legend);

const options = {
  maintainAspectRatio: false, // Set to false to allow manual control of the chart size
  responsive: true,
  height: 1000,
  width: 400,
  plugins: {
    datalabels: {
      color: "black",
      formatter: (value, context) => (value !== 0 ? value : null), // Customize the label format
    },
    legend: {
      labels: {
        font: {
          family: "Arial",
          size: 12,
          weight: 100,
        },
      },
      display: true,
      position: "right",
    },
  },
};

const pieChartStyle = {
  // margin: "10px",
  // padding: "10px",
};

export default function Dashboard({ setIsAllowed }) {
  // const [isLoading, setIsLoading] = useState(true);
  // const [isAllowed, setIsAllowed] = useState(false);

  // const frameworkNames = [
  //   { text: "QAF Maven BDD", value: "qaf" },
  //   { text: "Selenium Java", value: "selenium" },
  //   { text: "Appium Java", value: "appium" },
  // ];

  // const sourcesNames = [
  //   { text: "User Story", value: "userStory" },
  //   { text: "Manual Test Case", value: "manual" },
  //   { text: "Run Time", value: "fly" },
  // ];

  // useEffect(() => {
  //   fetch(url)
  //     .then((res) => res.json())
  //     .then((res) => {
  //       console.log(res);
  //       setData(res.data);
  //       setIsLoading(false);
  //       setIsAllowed(res.isAllowed);
  //     })
  //     .catch((err) => console.error("Error:", err));
  //   // eslint-disable-next-line
  // }, []);

  const email = useSelector((state) => state.email.value);
  const [data, setData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    fetch(`${url}email`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ email }),
    })
      .then((res) => res.json())
      .then((res) => {
        setData(res.data || {});
        setIsLoading(false);
        setIsAllowed(res.isAllowed !== false);
      })
      .catch((err) => {
        console.error("Error fetching dashboard data:", err);
        setData({});
        setIsLoading(false);
        setIsAllowed(true);
      });
  }, [email, setIsAllowed]);

  return isLoading ? (
    <div
      style={{
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        height: "100vh",
      }}
    >
      <div
        className="loader"
        id="loadingDiv"
        style={{
          display: "block",
          border: "10px solid #f3f3f3",
          borderTop: "10px solid #3498db",
          width: "100px",
          height: "100px",
        }}
      />
    </div>
  ) : (
    <>
      <h3
        style={{
          display: "flex",
          justifyContent: "center",
          padding: "10px 0px 10px 0px",
          backgroundColor: "#7772a717",
          margin: "0px",
        }}
      >
        GENAI - AN AUTONOMOUS TESTING SOLUTION
      </h3>
      <h4
        style={{
          padding: "10px",
          fontSize: "20px",
          backgroundColor: "#7772a74a",
        }}
      >
        Insights on Generated Test Automation Scripts
      </h4>

      <div
        className="flex p-2 text-base mt-4"
        style={{ backgroundColor: "#7772a738", width: "100%" }}
      >
        <Card
          style={{
            margin: "10px",
            width: "50%",
          }}
        >
          <Card.Body style={{ padding: "15px 20px 0px 20px" }}>
            <div>
              <ListGroup>
                <Table>
                  <tbody>
                    <tr>
                      <th>Total Scripts Generated</th>
                      <th>
                        {data
                          ? (data.manual || 0) +
                          (data.userStory || 0) +
                          (data.fly || 0)
                          : 0}
                      </th>
                    </tr>
                  </tbody>
                </Table>
              </ListGroup>
            </div>
          </Card.Body>
        </Card>
      </div>

      <div
        className="flex flex-row text-base mt-4"
        style={{ backgroundColor: "#945cd54f" }}
      >
        {/* <Card
        style={{
          margin: "10px",
          width: "400px",
          textAlign: "center",
          // background: "linear-gradient( to right,#0072ff 50%, #0391A3 100% )",
          // color: "whitesmoke",
        }}
      >
        <Card.Body>
          <Card.Title style={{ fontSize: "18px" }}>
            Total Scripts Generated
          </Card.Title>
          <Card.Text>
            {data
              ? (data.manual || 0) + (data.userStory || 0) + (data.fly || 0)
              : 0}
          </Card.Text>
        </Card.Body>
      </Card> */}
        <Card
          style={{
            margin: "10px",
            width: "50%",
            textAlign: "center",
            // background: "linear-gradient( to right,#0072ff 50%, #0391A3 100% )",
            // color: "whitesmoke",
          }}
        >
          <Card.Body>
            <Card.Title style={{ fontSize: "18px" }}>
              Scripts Generated Framework Wise
            </Card.Title>
            {/* <Card.Text>
            {data
              ? frameworkNames.map((frameworkName, i) => (
                  <div key={i}>
                    {frameworkName.text} - {data[frameworkName.value]}
                  </div>
                ))
              : null}
          </Card.Text> */}
          </Card.Body>
          <div style={{ background: "white", margin: "10px" }}>
            {data ? (
              <Pie
                style={pieChartStyle}
                options={options}
                plugins={[ChartDataLabels]}
                data={{
                  labels: [
                    "Open Source QAF",
                    "Selenium TestNG",
                    "Appium Java",
                    "Manual Test Case",
                    "API Test Case",
                  ],
                  datasets: [
                    {
                      label: "Scripts Generated Framework Wise",
                      data: [
                        data.qaf,
                        data.selenium,
                        data.appium,
                        data.manualTestCase,
                        data.apiTestCase,
                      ],
                      backgroundColor: [
                        "rgba(255, 99, 132, 0.2)",
                        "rgba(54, 162, 235, 0.2)",
                        "rgba(255, 206, 86, 0.2)",
                        "rgba(144, 238, 144, 0.2)",
                        "rgba(160, 32, 240, 0.2)",
                      ],
                      borderColor: [
                        "rgba(255, 99, 132, 1)",
                        "rgba(54, 162, 235, 1)",
                        "rgba(255, 206, 86, 1)",
                        "rgba(144, 238, 144, 1)",
                        "rgba(160, 32, 240, 1)",
                      ],
                      borderWidth: 1,
                    },
                  ],
                }}
              />
            ) : null}
          </div>
        </Card>
        <Card
          style={{
            margin: "10px",
            width: "50%",
            textAlign: "center",
            // background: "linear-gradient( to right,#0072ff 50%, #0391A3 100% )",
            // color: "whitesmoke",
          }}
        >
          <Card.Body>
            <Card.Title style={{ fontSize: "18px" }}>
              Source for Script Generation
            </Card.Title>
            {/* <Card.Text>
            {data
              ? sourcesNames.map((sourcesName, i) => (
                  <div key={i}>
                    {sourcesName.text} - {data[sourcesName.value]}
                  </div>
                ))
              : null}
          </Card.Text> */}
          </Card.Body>
          <div style={{ background: "white", margin: "10px" }}>
            {data ? (
              <Pie
                style={pieChartStyle}
                options={options}
                plugins={[ChartDataLabels]}
                data={{
                  labels: ["User Story", "Manual Test Case", "Run Time"],
                  datasets: [
                    {
                      label: "Source for Script Generation",
                      data: [data.userStory, data.manual, data.fly],
                      backgroundColor: [
                        "rgba(75, 192, 192, 0.2)",
                        "rgba(153, 102, 255, 0.2)",
                        "rgba(255, 159, 64, 0.2)",
                      ],
                      borderColor: [
                        "rgba(75, 192, 192, 1)",
                        "rgba(153, 102, 255, 1)",
                        "rgba(255, 159, 64, 1)",
                      ],
                      borderWidth: 1,
                    },
                  ],
                }}
              />
            ) : null}
          </div>
        </Card>
      </div>

      <div
        className="flex p-2 text-base mt-4"
        style={{ backgroundColor: "#7772a738", width: "100%" }}
      >
        <Card
          style={{
            margin: "10px",
            width: "100%",
            // background: "linear-gradient( to right,#0072ff 50%, #0391A3 100% )",
            // color: "whitesmoke",
          }}
        >
          <Card.Body>
            <Card.Title>Test Case Details</Card.Title>
            <div>
              <ListGroup>
                <Table striped bordered hover /*variant="dark"*/>
                  <thead>
                    <tr>
                      <th>Sl. No</th>
                      <th>Automation Framework</th>
                      <th>Test Case Name</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>1</td>
                      <td>Open Source QAF</td>
                      <td>
                        {data
                          ? data.qafFile
                            ? data.qafFile.map((val, i) =>
                              i !== data.qafFile.length - 1
                                ? `${val}, `
                                : `${val}`
                            )
                            : ""
                          : ""}
                      </td>
                    </tr>
                    <tr>
                      <td>2</td>
                      <td>Selenium TestNG</td>
                      <td>
                        {data
                          ? data.seleniumFile
                            ? data.seleniumFile.map((val, i) =>
                              i !== data.seleniumFile.length - 1
                                ? `${val}, `
                                : `${val}`
                            )
                            : ""
                          : ""}
                      </td>
                    </tr>
                    <tr>
                      <td>3</td>
                      <td>Appium Java</td>
                      <td>
                        {data
                          ? data.appiumFile
                            ? data.appiumFile.map((val, i) =>
                              i !== data.appiumFile.length - 1
                                ? `${val}, `
                                : `${val}`
                            )
                            : ""
                          : ""}
                      </td>
                    </tr>
                    <tr>
                      <td>4</td>
                      <td>Manual Test Case</td>
                      <td>
                        {data
                          ? data.manualTestCaseFile
                            ? data.manualTestCaseFile.map((val, i) =>
                              i !== data.manualTestCaseFile.length - 1
                                ? `${val}, `
                                : `${val}`
                            )
                            : ""
                          : ""}
                      </td>
                    </tr>
                    <tr>
                      <td>5</td>
                      <td>API Test Case</td>
                      <td>
                        {data
                          ? data.apiTestCaseFile
                            ? data.apiTestCaseFile.map((val, i) =>
                              i !== data.apiTestCaseFile.length - 1
                                ? `${val}, `
                                : `${val}`
                            )
                            : ""
                          : ""}
                      </td>
                    </tr>
                  </tbody>
                </Table>
              </ListGroup>
            </div>
          </Card.Body>
        </Card>
      </div>
    </>
  );
}
