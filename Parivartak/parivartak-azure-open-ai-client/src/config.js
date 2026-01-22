const getServerUrl = () => {
    const hostname = window.location.hostname;

    if (hostname.includes('assurealpha.azurewebsites.net')) {
        return "/parivartak-api/";
    }

    if (hostname.includes('parivartakclient.azurewebsites.net')) {
        return "https://parivartakserver.azurewebsites.net/";
    }

    if (hostname.includes('marriott')) {
        return "https://marriottserver.azurewebsites.net/";
    }

    if (hostname === 'localhost' || hostname === '127.0.0.1') {
        return "http://localhost:5005/";
    }

    return `http://${hostname}:5005/`;
};

export const url = getServerUrl();
