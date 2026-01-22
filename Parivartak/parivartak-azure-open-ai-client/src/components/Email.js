import React, { useEffect } from "react";
import { useNavigate } from "react-router-dom";

export default function Email({ setIsAllowed }) {
  const navigate = useNavigate();

  useEffect(() => {
    setIsAllowed(true);
    navigate("/home");
  }, [setIsAllowed, navigate]);

  return (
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
  );
}
