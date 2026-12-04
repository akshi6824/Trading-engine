import {
  AuthenticationDetails,
  CognitoUser,
  CognitoUserAttribute,
  CognitoUserPool,
} from "amazon-cognito-identity-js";

const userPool = new CognitoUserPool({
  UserPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID,
  ClientId: import.meta.env.VITE_COGNITO_CLIENT_ID,
});

function sessionToUser(session) {
  const idTokenObj = session.getIdToken();
  const payload = idTokenObj.decodePayload();
  const rawGroups = payload["cognito:groups"];
  const groups = Array.isArray(rawGroups)
    ? rawGroups
    : rawGroups
      ? [String(rawGroups)]
      : [];

  return {
    idToken: idTokenObj.getJwtToken(),
    email: payload.email || payload["cognito:username"] || payload.sub,
    sub: payload.sub,
    groups,
  };
}

export function getCurrentSession() {
  return new Promise((resolve) => {
    const cognitoUser = userPool.getCurrentUser();
    if (!cognitoUser) {
      resolve(null);
      return;
    }

    cognitoUser.getSession((err, session) => {
      if (err || !session || !session.isValid()) {
        resolve(null);
        return;
      }
      resolve(sessionToUser(session));
    });
  });
}

export function signIn(email, password) {
  return new Promise((resolve, reject) => {
    const cleanEmail = email.trim();
    const cognitoUser = new CognitoUser({
      Username: cleanEmail,
      Pool: userPool,
    });
    const authDetails = new AuthenticationDetails({
      Username: cleanEmail,
      Password: password,
    });

    cognitoUser.authenticateUser(authDetails, {
      onSuccess(session) {
        resolve(sessionToUser(session));
      },
      onFailure(err) {
        reject(new Error(err.message || "Sign-in failed"));
      },
      newPasswordRequired() {
        reject(
          new Error(
            "This account requires a password change in AWS Cognito before signing in."
          )
        );
      },
    });
  });
}

export function signUp(email, password) {
  return new Promise((resolve, reject) => {
    const cleanEmail = email.trim();
    const attrs = [
      new CognitoUserAttribute({ Name: "email", Value: cleanEmail }),
    ];

    userPool.signUp(cleanEmail, password, attrs, null, (err, result) => {
      if (err) {
        reject(new Error(err.message || "Registration failed"));
        return;
      }
      resolve({ userConfirmed: Boolean(result?.userConfirmed) });
    });
  });
}

export function confirmSignUp(email, code) {
  return new Promise((resolve, reject) => {
    const cognitoUser = new CognitoUser({
      Username: email.trim(),
      Pool: userPool,
    });

    cognitoUser.confirmRegistration(code.trim(), true, (err) => {
      if (err) {
        reject(new Error(err.message || "Verification failed"));
        return;
      }
      resolve();
    });
  });
}

export function signOut() {
  const cognitoUser = userPool.getCurrentUser();
  if (cognitoUser) {
    cognitoUser.signOut();
  }
}

