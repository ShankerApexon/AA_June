import React from "react";
import { Nav } from "react-bootstrap";
import { Link } from "react-router-dom";

export const sideBtns = [
  { text: "Dashboard", to: "/home" },
  { text: "Test Script From Existing Artifacts", to: "/upload" },
  { text: "Generate New Scripts", to: "/new" },
];

export default function Sidebar(isAllowed) {
  return (
    <>
      <Nav
        className="sidebar w-1/6 sticky-top"
        style={{
          background: "#7f778b",
          // "linear-gradient( to right,#254060 20%, #254165 40%, #402965 70%, #0391A3 100% )",
        }}
      >
        <div className="position-sticky">
          <ul className="nav flex-column">
            {sideBtns.map((sideBtn, i) => (
              <li key={i} className="nav-item">
                <Link
                  to={sideBtn.to}
                  style={{
                    // visibility: isAllowed ? "visible" : "hidden",
                    // pointerEvents: isAllowed ? "none" : "",
                    width: "100%",
                    marginTop: "30px",
                    color: "white",
                    fontWeight: "bold",
                  }}
                  variant="primary"
                  className="nav-link"
                >
                  {sideBtn.text}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </Nav>
    </>
  );
}
