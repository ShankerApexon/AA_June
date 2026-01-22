import { createSlice } from "@reduxjs/toolkit";

const initialState = {
  value: sessionStorage.getItem("email") || "default@user.com",
};

export const emailSlice = createSlice({
  name: "email",
  initialState,
  reducers: {
    updateEmail: (state, action) => {
      sessionStorage.setItem("email", action.payload);
      state.value = action.payload;
    },
  },
});

export const { updateEmail } = emailSlice.actions;

export default emailSlice.reducer;
