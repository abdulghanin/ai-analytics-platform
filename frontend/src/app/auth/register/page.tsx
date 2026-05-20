"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { motion } from "framer-motion";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Eye, EyeOff, Loader2, Bot, Globe } from "lucide-react";
import { useAuthStore } from "@/stores/auth.store";
import { authAPI } from "@/lib/api";
import { cn } from "@/lib/utils";

const schema = z.object({
  email: z.string().email("Invalid email"),
  username: z.string().min(3).max(50).regex(/^[a-zA-Z0-9_-]+$/, "Alphanumeric, underscore, dash only"),
  full_name: z.string().min(2).max(255),
  full_name_ar: z.string().optional(),
  password: z.string().min(8).regex(/[A-Z]/, "Need uppercase").regex(/[0-9]/, "Need digit"),
  organization: z.string().optional(),
  preferred_language: z.enum(["en", "ar"]),
});
type FormData = z.infer<typeof schema>;

export default function RegisterPage() {
  const router = useRouter();
  const { login, language, setLanguage } = useAuthStore();
  const [showPassword, setShowPassword] = useState(false);
  const isAr = language === "ar";

  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: { preferred_language: language },
  });

  const onSubmit = async (data: FormData) => {
    try {
      await authAPI.register(data);
      const loginRes = await authAPI.login(data.email, data.password);
      const { access_token, refresh_token } = loginRes.data;
      const meRes = await authAPI.me();
      login(meRes.data, access_token, refresh_token);
      router.push("/dashboard");
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      toast.error(msg || (isAr ? "فشل إنشاء الحساب" : "Registration failed"));
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        className="w-full max-w-md"
      >
        <div className="flex flex-col items-center mb-8">
          <div className="w-12 h-12 rounded-2xl gradient-brand flex items-center justify-center mb-4">
            <Bot className="text-white" size={22} />
          </div>
          <h1 className="text-2xl font-bold text-foreground">
            {isAr ? "إنشاء حساب جديد" : "Create your account"}
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            {isAr ? "منصة التحليلات الذكية" : "AI Analytics Platform"}
          </p>
        </div>

        <div className="bg-card border border-border rounded-2xl p-6 shadow-sm">
          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4" dir={isAr ? "rtl" : "ltr"}>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-medium text-foreground mb-1.5 block">
                  {isAr ? "الاسم الكامل" : "Full Name"} *
                </label>
                <input {...register("full_name")}
                  className={cn("w-full px-3 py-2.5 rounded-lg border text-sm bg-background focus:outline-none focus:ring-2 focus:ring-ring",
                    errors.full_name ? "border-destructive" : "border-border")}
                  placeholder={isAr ? "الاسم" : "Your name"} />
                {errors.full_name && <p className="text-xs text-destructive mt-1">{errors.full_name.message}</p>}
              </div>
              <div>
                <label className="text-xs font-medium text-foreground mb-1.5 block">
                  {isAr ? "اسم المستخدم" : "Username"} *
                </label>
                <input {...register("username")}
                  className={cn("w-full px-3 py-2.5 rounded-lg border text-sm bg-background focus:outline-none focus:ring-2 focus:ring-ring",
                    errors.username ? "border-destructive" : "border-border")}
                  placeholder="username" dir="ltr" />
                {errors.username && <p className="text-xs text-destructive mt-1">{errors.username.message}</p>}
              </div>
            </div>

            <div>
              <label className="text-xs font-medium text-foreground mb-1.5 block">
                {isAr ? "البريد الإلكتروني" : "Email"} *
              </label>
              <input {...register("email")} type="email" dir="ltr"
                className={cn("w-full px-3 py-2.5 rounded-lg border text-sm bg-background focus:outline-none focus:ring-2 focus:ring-ring",
                  errors.email ? "border-destructive" : "border-border")}
                placeholder="you@example.com" />
              {errors.email && <p className="text-xs text-destructive mt-1">{errors.email.message}</p>}
            </div>

            <div>
              <label className="text-xs font-medium text-foreground mb-1.5 block">
                {isAr ? "كلمة المرور" : "Password"} *
              </label>
              <div className="relative">
                <input {...register("password")} type={showPassword ? "text" : "password"} dir="ltr"
                  className={cn("w-full px-3 py-2.5 pe-10 rounded-lg border text-sm bg-background focus:outline-none focus:ring-2 focus:ring-ring",
                    errors.password ? "border-destructive" : "border-border")}
                  placeholder="Min 8 chars, 1 uppercase, 1 digit" />
                <button type="button" onClick={() => setShowPassword(!showPassword)}
                  className="absolute inset-e-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground">
                  {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
              {errors.password && <p className="text-xs text-destructive mt-1">{errors.password.message}</p>}
            </div>

            <div>
              <label className="text-xs font-medium text-foreground mb-1.5 block">
                {isAr ? "المنظمة" : "Organization"}
              </label>
              <input {...register("organization")}
                className="w-full px-3 py-2.5 rounded-lg border border-border text-sm bg-background focus:outline-none focus:ring-2 focus:ring-ring"
                placeholder={isAr ? "اختياري" : "Optional"} />
            </div>

            <div>
              <label className="text-xs font-medium text-foreground mb-1.5 block">
                <Globe size={12} className="inline me-1" />
                {isAr ? "اللغة المفضلة" : "Preferred Language"}
              </label>
              <select {...register("preferred_language")}
                className="w-full px-3 py-2.5 rounded-lg border border-border text-sm bg-background focus:outline-none focus:ring-2 focus:ring-ring">
                <option value="en">English</option>
                <option value="ar">العربية</option>
              </select>
            </div>

            <button type="submit" disabled={isSubmitting}
              className="w-full py-2.5 rounded-xl gradient-brand text-white text-sm font-semibold hover:opacity-90 transition-opacity disabled:opacity-50 flex items-center justify-center gap-2 mt-2">
              {isSubmitting && <Loader2 size={15} className="animate-spin" />}
              {isSubmitting
                ? (isAr ? "جاري الإنشاء..." : "Creating account...")
                : (isAr ? "إنشاء الحساب" : "Create Account")}
            </button>
          </form>

          <p className="text-center text-xs text-muted-foreground mt-5">
            {isAr ? "لديك حساب بالفعل؟" : "Already have an account?"}{" "}
            <Link href="/auth/login" className="text-primary font-medium hover:underline">
              {isAr ? "تسجيل الدخول" : "Sign in"}
            </Link>
          </p>
        </div>
      </motion.div>
    </div>
  );
}
