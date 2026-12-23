import com.android.apksig.ApkVerifier;
import com.android.apksig.SigningCertificateLineage;
import java.io.File;
import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

public class VerifyApkCert {
    private static String sha1Hex(MessageDigest sha1, X509Certificate cert) throws Exception {
        sha1.reset();
        byte[] bytes = sha1.digest(cert.getEncoded());
        StringBuilder out = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) {
            out.append(String.format("%02x", b & 0xff));
        }
        return out.toString();
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("Usage: VerifyApkCert <apk>");
        }

        ApkVerifier.Result result = new ApkVerifier.Builder(new File(args[0])).build().verify();
        if (!result.isVerified()) {
            System.err.println("APK signature verification failed: " + result.getErrors());
            System.exit(1);
        }

        MessageDigest sha1 = MessageDigest.getInstance("SHA-1");
        Set<String> fingerprints = new LinkedHashSet<>();

        List<X509Certificate> certs = result.getSignerCertificates();
        if (certs != null) {
            for (X509Certificate cert : certs) {
                fingerprints.add(sha1Hex(sha1, cert));
            }
        }

        // Include cryptographically verified v3 key-rotation lineage certs so
        // apps that rotated keys (e.g. Instagram -> Meta) still match their
        // original pinned certificate fingerprint.
        SigningCertificateLineage lineage = result.getSigningCertificateLineage();
        if (lineage != null) {
            for (X509Certificate cert : lineage.getCertificatesInLineage()) {
                fingerprints.add(sha1Hex(sha1, cert));
            }
        }

        if (fingerprints.isEmpty()) {
            System.err.println("No signer certificates found");
            System.exit(1);
        }

        for (String fingerprint : fingerprints) {
            System.out.println(fingerprint);
        }
    }
}
