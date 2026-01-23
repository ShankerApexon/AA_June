import "./App.css";
import React, { useState, useEffect, useMemo } from "react";
import Dashboard from "./components/Dashboard";
import NewForm from "./components/NewForm";
import UploadUi from "./components/UploadUi";
import Sidebar from "./components/Sidebar";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { useSelector, useDispatch } from "react-redux";
import { updateEmail } from "./redux/emailSlice";

const getBasename = () => {
  const path = window.location.pathname;
  if (path.startsWith('/parivartak')) {
    return '/parivartak';
  }
  return '';
};

function App() {
  const [isAllowed, setIsAllowed] = useState(true);
  const email = useSelector((state) => state.email.value);
  const dispatch = useDispatch();
  const basename = useMemo(() => getBasename(), []);

  useEffect(() => {
    if (!email) {
      dispatch(updateEmail("default@user.com"));
    }
  }, [email, dispatch]);

  return (
    <BrowserRouter
      basename={basename}
      future={{
        v7_startTransition: true,
        v7_relativeSplatPath: true,
      }}
    >
      <div className="App flex">
        <Sidebar />
        <div className="main w-[85%]" style={{ background: "#9d9c9c26" }}>
          {isAllowed ? (
            <>
              <Routes>
                <Route path="/" element={<Navigate to="/home" replace />} />
                <Route
                  path="/home"
                  element={<Dashboard setIsAllowed={setIsAllowed} />}
                />
                <Route path="/upload" element={<UploadUi />} />
                <Route path="/new" element={<NewForm />} />
                <Route path="/email" element={<Navigate to="/home" replace />} />
              </Routes>
            </>
          ) : (
            <h6
              style={{
                display: "flex",
                justifyContent: "center",
                marginTop: "20px",
              }}
            >
              You're Not Allowed To use this Site
            </h6>
          )}
        </div>
      </div>
    </BrowserRouter>
  );
}

export default App;
