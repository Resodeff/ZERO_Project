import cProfile
import pstats
import io

# Công tắc: True là BẬT đo hiệu năng, False là TẮT hoàn toàn
ENABLE_PROFILING = False 

def profile_code(func):
    if not ENABLE_PROFILING:
        return func  # Nếu tắt, trả về hàm gốc luôn, không tốn 1 mili-giây nào để đo đạc
        
    def wrapper(*args, **kwargs):
        pr = cProfile.Profile()
        pr.enable()
        result = func(*args, **kwargs)
        pr.disable()
        
        s = io.StringIO()
        ps = pstats.Stats(pr, stream=s).sort_stats('cumulative')
        ps.print_stats(30)
        
        print("\n" + "="*25 + " ZERO AI - BÁO CÁO HIỆU NĂNG (cProfile) " + "="*25)
        print(s.getvalue())
        print("="*88 + "\n")
        return result
    return wrapper